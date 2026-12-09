"""OAuth 2.1 (PKCE + Dynamic Client Registration) service layer."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
    verify_pkce_s256,
)
from app.models import OAuthAuthCode, OAuthClient, OAuthConnection, User

ACCESS_TOKEN_TTL_MINUTES = 60 * 24  # 24 hours; refresh_token keeps long-lived sessions working
AUTH_CODE_TTL_MINUTES = 5


class OAuthError(Exception):
    """Structured OAuth 2.1 error suitable for JSON or HTML error responses."""

    def __init__(self, error: str, description: str, status_code: int = 400):
        super().__init__(description)
        self.error = error
        self.description = description
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _friendly_client_name(raw_name: str | None, redirect_uris: list[str]) -> str:
    name = (raw_name or "").strip()
    if name:
        return name[:255]
    for uri in redirect_uris:
        host = urlparse(uri).hostname or ""
        if "chatgpt" in host or "openai" in host:
            return "ChatGPT"
        if "claude" in host or "anthropic" in host:
            return "Claude"
        if host:
            return host
    return "MCP Client"


async def register_client(
    session: AsyncSession,
    *,
    client_name: str | None,
    redirect_uris: list[str],
    grant_types: list[str] | None = None,
    response_types: list[str] | None = None,
    token_endpoint_auth_method: str = "none",
    client_uri: str | None = None,
) -> OAuthClient:
    if not redirect_uris:
        raise OAuthError("invalid_client_metadata", "At least one redirect_uri is required.")
    for uri in redirect_uris:
        parsed = urlparse(uri)
        if parsed.scheme not in {"https", "http"} and "://" not in uri:
            raise OAuthError("invalid_redirect_uri", f"Invalid redirect_uri: {uri}")

    client = OAuthClient(
        client_id=generate_opaque_token("pm_cli_"),
        client_name=_friendly_client_name(client_name, redirect_uris),
        redirect_uris=redirect_uris,
        grant_types=grant_types or ["authorization_code", "refresh_token"],
        response_types=response_types or ["code"],
        token_endpoint_auth_method=token_endpoint_auth_method or "none",
        client_uri=client_uri,
    )
    session.add(client)
    await session.commit()
    await session.refresh(client)
    return client


async def get_client(session: AsyncSession, client_id: str) -> OAuthClient | None:
    return await session.get(OAuthClient, client_id)


async def authenticate_or_register_user(
    session: AsyncSession,
    *,
    mode: str,
    email: str,
    password: str,
    confirm_password: str = "",
) -> User:
    normalized = email.strip().lower()
    if not normalized or "@" not in normalized:
        raise ValueError("Enter a valid email address.")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")

    if mode == "register":
        if password != confirm_password:
            raise ValueError("Passwords do not match.")
        if await session.scalar(select(User).where(User.email == normalized)):
            raise ValueError("An account with this email already exists. Sign in instead.")
        user = User(email=normalized, password_hash=hash_password(password))
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user

    user = await session.scalar(select(User).where(User.email == normalized))
    if not user or not verify_password(password, user.password_hash):
        raise ValueError("Email or password is incorrect.")
    return user


async def create_auth_code(
    session: AsyncSession,
    *,
    client: OAuthClient,
    user: User,
    redirect_uri: str,
    code_challenge: str,
    code_challenge_method: str,
    scope: str,
    resource: str | None,
) -> str:
    raw_code = generate_opaque_token("pm_code_")
    row = OAuthAuthCode(
        code_hash=hash_token(raw_code),
        client_id=client.client_id,
        user_id=user.id,
        redirect_uri=redirect_uri,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
        scope=scope or "mcp:tools",
        resource=resource,
        expires_at=_now() + timedelta(minutes=AUTH_CODE_TTL_MINUTES),
    )
    session.add(row)
    await session.commit()
    return raw_code


def _issue_token_pair(user_id: uuid.UUID, connection: OAuthConnection) -> tuple[dict, str]:
    refresh_token = generate_opaque_token("pm_rt_")
    connection.refresh_token_hash = hash_token(refresh_token)
    connection.last_used_at = _now()
    access_token = create_access_token(
        str(user_id),
        connection_id=str(connection.id),
        expires_minutes=ACCESS_TOKEN_TTL_MINUTES,
    )
    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_TTL_MINUTES * 60,
        "refresh_token": refresh_token,
        "scope": connection.scope,
    }, refresh_token


async def exchange_code_for_tokens(
    session: AsyncSession,
    *,
    code: str,
    client_id: str | None,
    redirect_uri: str | None,
    code_verifier: str | None,
) -> dict:
    if not code or not code_verifier:
        raise OAuthError("invalid_request", "Missing code or code_verifier.")

    row = await session.get(OAuthAuthCode, hash_token(code))
    if not row or row.used_at is not None:
        raise OAuthError("invalid_grant", "Authorization code is invalid or already used.")
    if row.expires_at < _now():
        raise OAuthError("invalid_grant", "Authorization code has expired.")
    if client_id and row.client_id != client_id:
        raise OAuthError("invalid_grant", "client_id does not match authorization code.")
    if redirect_uri and row.redirect_uri != redirect_uri:
        raise OAuthError("invalid_grant", "redirect_uri does not match authorization code.")
    if row.code_challenge_method != "S256" or not verify_pkce_s256(code_verifier, row.code_challenge):
        raise OAuthError("invalid_grant", "PKCE verification failed.")

    client = await session.get(OAuthClient, row.client_id)
    if not client:
        raise OAuthError("invalid_client", "OAuth client no longer exists.")

    row.used_at = _now()

    # Reuse active connection for this (user, client) so re-authorizing doesn't create duplicates.
    existing = await session.scalar(
        select(OAuthConnection).where(
            OAuthConnection.user_id == row.user_id,
            OAuthConnection.client_id == row.client_id,
            OAuthConnection.revoked_at.is_(None),
        )
    )
    if existing:
        connection = existing
        connection.client_name = client.client_name
        connection.scope = row.scope
    else:
        connection = OAuthConnection(
            user_id=row.user_id,
            client_id=row.client_id,
            client_name=client.client_name,
            redirect_host=urlparse(row.redirect_uri).hostname,
            scope=row.scope,
        )
        session.add(connection)
        await session.flush()

    payload, _ = _issue_token_pair(row.user_id, connection)
    await session.commit()
    return payload


async def refresh_oauth_tokens(
    session: AsyncSession,
    *,
    refresh_token: str,
    client_id: str | None = None,
) -> dict:
    if not refresh_token:
        raise OAuthError("invalid_request", "Missing refresh_token.")

    connection = await session.scalar(
        select(OAuthConnection).where(
            OAuthConnection.refresh_token_hash == hash_token(refresh_token),
            OAuthConnection.revoked_at.is_(None),
        )
    )
    if not connection:
        raise OAuthError("invalid_grant", "Refresh token is invalid or revoked.")
    if client_id and connection.client_id != client_id:
        raise OAuthError("invalid_grant", "client_id does not match refresh token.")

    payload, _ = _issue_token_pair(connection.user_id, connection)
    await session.commit()
    return payload


async def list_user_connections(session: AsyncSession, user_id: uuid.UUID) -> list[OAuthConnection]:
    rows = await session.scalars(
        select(OAuthConnection)
        .where(OAuthConnection.user_id == user_id, OAuthConnection.revoked_at.is_(None))
        .order_by(OAuthConnection.created_at.desc())
    )
    return list(rows)


async def revoke_connection(
    session: AsyncSession, user_id: uuid.UUID, connection_id: uuid.UUID
) -> bool:
    result = await session.execute(
        update(OAuthConnection)
        .where(
            OAuthConnection.id == connection_id,
            OAuthConnection.user_id == user_id,
            OAuthConnection.revoked_at.is_(None),
        )
        .values(revoked_at=_now(), refresh_token_hash=None)
    )
    await session.commit()
    return (result.rowcount or 0) > 0
