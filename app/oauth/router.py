"""OAuth 2.1 discovery, Dynamic Client Registration, authorize UI, and PKCE token endpoints."""
from __future__ import annotations

import time
from urllib.parse import urlencode, urlparse, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.postgres import get_session
from app.oauth.schemas import ClientRegistrationIn, ClientRegistrationOut
from app.oauth.templates import render_authorize_page
from app.services import oauth_service
from app.services.oauth_service import OAuthError

router = APIRouter(tags=["oauth"])


def effective_base_url(request: Request) -> str:
    """Prefer explicit non-local PUBLIC_BASE_URL; otherwise infer from proxy/request headers."""
    configured = get_settings().public_base_url.rstrip("/")
    if configured and not configured.startswith("http://localhost") and not configured.startswith("http://127.0.0.1"):
        return configured
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}".rstrip("/")


def _oauth_error_response(err: OAuthError) -> JSONResponse:
    return JSONResponse(
        status_code=err.status_code,
        content={"error": err.error, "error_description": err.description},
    )


def _append_query(url: str, params: dict[str, str]) -> str:
    parts = urlsplit(url)
    existing = parts.query
    added = urlencode({k: v for k, v in params.items() if v})
    query = f"{existing}&{added}" if existing and added else (existing or added)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def protected_resource_metadata(request: Request):
    base = effective_base_url(request)
    return {
        "resource": f"{base}/mcp",
        "authorization_servers": [base],
        "scopes_supported": ["mcp:tools"],
        "bearer_methods_supported": ["header"],
    }


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/openid-configuration")
async def authorization_server_metadata(request: Request):
    base = effective_base_url(request)
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "scopes_supported": ["mcp:tools"],
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
    }


@router.post("/oauth/register", response_model=ClientRegistrationOut, status_code=201)
async def register_client(
    body: ClientRegistrationIn,
    session: AsyncSession = Depends(get_session),
):
    try:
        client = await oauth_service.register_client(
            session,
            client_name=body.client_name,
            redirect_uris=body.redirect_uris,
            grant_types=body.grant_types,
            response_types=body.response_types,
            token_endpoint_auth_method=body.token_endpoint_auth_method,
            client_uri=body.client_uri,
        )
    except OAuthError as err:
        return _oauth_error_response(err)

    return ClientRegistrationOut(
        client_id=client.client_id,
        client_name=client.client_name,
        redirect_uris=client.redirect_uris,
        grant_types=client.grant_types,
        response_types=client.response_types,
        token_endpoint_auth_method=client.token_endpoint_auth_method,
        client_id_issued_at=int(time.time()),
    )


async def _validate_authorize_request(
    session: AsyncSession,
    *,
    client_id: str,
    redirect_uri: str,
    response_type: str,
    code_challenge: str,
    code_challenge_method: str,
):
    client = await oauth_service.get_client(session, client_id)
    if not client:
        raise OAuthError("invalid_client", "Unknown client_id. Re-add the connector to register again.")
    if redirect_uri not in client.redirect_uris:
        raise OAuthError("invalid_request", "redirect_uri does not match registered client.")
    if response_type != "code":
        raise OAuthError("unsupported_response_type", "Only response_type=code is supported.")
    if not code_challenge or code_challenge_method != "S256":
        raise OAuthError("invalid_request", "PKCE with code_challenge_method=S256 is required.")
    return client


@router.get("/oauth/authorize", response_class=HTMLResponse)
async def authorize_form(
    client_id: str = Query(...),
    redirect_uri: str = Query(...),
    response_type: str = Query("code"),
    code_challenge: str = Query(""),
    code_challenge_method: str = Query("S256"),
    state: str = Query(""),
    scope: str = Query("mcp:tools"),
    resource: str = Query(""),
    session: AsyncSession = Depends(get_session),
):
    try:
        client = await _validate_authorize_request(
            session,
            client_id=client_id,
            redirect_uri=redirect_uri,
            response_type=response_type,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
        )
    except OAuthError as err:
        return HTMLResponse(
            f"<h2>Authorization Error</h2><p>{err.description}</p>",
            status_code=err.status_code,
        )

    return HTMLResponse(
        render_authorize_page(
            client_name=client.client_name,
            redirect_host=urlparse(redirect_uri).hostname or "",
            client_id=client_id,
            redirect_uri=redirect_uri,
            state=state,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
            scope=scope,
            resource=resource,
        )
    )


@router.post("/oauth/authorize")
async def authorize_submit(
    mode: str = Form("login"),
    email: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(""),
    client_id: str = Form(...),
    redirect_uri: str = Form(...),
    state: str = Form(""),
    code_challenge: str = Form(...),
    code_challenge_method: str = Form("S256"),
    scope: str = Form("mcp:tools"),
    resource: str = Form(""),
    session: AsyncSession = Depends(get_session),
):
    try:
        client = await _validate_authorize_request(
            session,
            client_id=client_id,
            redirect_uri=redirect_uri,
            response_type="code",
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
        )
    except OAuthError as err:
        return HTMLResponse(
            f"<h2>Authorization Error</h2><p>{err.description}</p>",
            status_code=err.status_code,
        )

    try:
        user = await oauth_service.authenticate_or_register_user(
            session,
            mode=mode,
            email=email,
            password=password,
            confirm_password=confirm_password,
        )
    except ValueError as exc:
        return HTMLResponse(
            render_authorize_page(
                client_name=client.client_name,
                redirect_host=urlparse(redirect_uri).hostname or "",
                client_id=client_id,
                redirect_uri=redirect_uri,
                state=state,
                code_challenge=code_challenge,
                code_challenge_method=code_challenge_method,
                scope=scope,
                resource=resource,
                mode=mode,
                email=email,
                error=str(exc),
            ),
            status_code=400,
        )

    code = await oauth_service.create_auth_code(
        session,
        client=client,
        user=user,
        redirect_uri=redirect_uri,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
        scope=scope,
        resource=resource or None,
    )
    target = _append_query(redirect_uri, {"code": code, "state": state})
    return RedirectResponse(url=target, status_code=302)


@router.post("/oauth/token")
async def token_exchange(request: Request, session: AsyncSession = Depends(get_session)):
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        data = await request.json()
    else:
        form = await request.form()
        data = dict(form)

    grant_type = data.get("grant_type")
    try:
        if grant_type == "authorization_code":
            tokens = await oauth_service.exchange_code_for_tokens(
                session,
                code=str(data.get("code") or ""),
                client_id=data.get("client_id"),
                redirect_uri=data.get("redirect_uri"),
                code_verifier=data.get("code_verifier"),
            )
            return JSONResponse(tokens)
        if grant_type == "refresh_token":
            tokens = await oauth_service.refresh_oauth_tokens(
                session,
                refresh_token=str(data.get("refresh_token") or ""),
                client_id=data.get("client_id"),
            )
            return JSONResponse(tokens)
        raise OAuthError("unsupported_grant_type", f"Unsupported grant_type: {grant_type}")
    except OAuthError as err:
        return _oauth_error_response(err)
