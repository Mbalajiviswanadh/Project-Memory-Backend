"""Resolves a bearer credential (JWT, OAuth connection token, or API key) to a user id."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update

from app.core.security import decode_access_token_payload, hash_api_key
from app.db.postgres import SessionLocal
from app.models import ApiKey, OAuthConnection


async def user_id_from_credential(token: str) -> str | None:
    if token.startswith("pm_"):
        async with SessionLocal() as session:
            row = await session.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(token)))
            return str(row.user_id) if row else None

    payload = decode_access_token_payload(token)
    if not payload:
        return None

    user_id = payload.get("sub")
    connection_id = payload.get("cid")
    if not connection_id:
        return user_id

    try:
        cid = uuid.UUID(connection_id)
    except ValueError:
        return None

    async with SessionLocal() as session:
        conn = await session.scalar(
            select(OAuthConnection).where(
                OAuthConnection.id == cid,
                OAuthConnection.revoked_at.is_(None),
            )
        )
        if not conn:
            return None
        await session.execute(
            update(OAuthConnection)
            .where(OAuthConnection.id == cid)
            .values(last_used_at=datetime.now(timezone.utc))
        )
        await session.commit()
        return str(conn.user_id)
