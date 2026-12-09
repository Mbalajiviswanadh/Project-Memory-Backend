"""Resolves a bearer credential (JWT or API key) to a user id."""
from sqlalchemy import select

from app.core.security import decode_access_token, hash_api_key
from app.db.postgres import SessionLocal
from app.models import ApiKey


async def user_id_from_credential(token: str) -> str | None:
    if token.startswith("pm_"):
        async with SessionLocal() as session:
            row = await session.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(token)))
            return str(row.user_id) if row else None
    return decode_access_token(token)
