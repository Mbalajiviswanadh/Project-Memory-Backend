import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user_id
from app.core.config import get_settings
from app.core.security import generate_api_key, hash_api_key
from app.db.postgres import get_session
from app.models import ApiKey
from app.schemas.auth import ConnectOut

router = APIRouter(prefix="/connect", tags=["connect"])


@router.get("", response_model=ConnectOut)
async def status(user_id: str = Depends(current_user_id), session: AsyncSession = Depends(get_session)):
    row = await session.scalar(select(ApiKey).where(ApiKey.user_id == uuid.UUID(user_id)))
    return ConnectOut(has_key=row is not None, key_prefix=row.prefix if row else None)


@router.post("", response_model=ConnectOut)
async def generate(user_id: str = Depends(current_user_id), session: AsyncSession = Depends(get_session)):
    """Creates (or replaces) the user's key. The full link is returned only this once."""
    uid = uuid.UUID(user_id)
    await session.execute(delete(ApiKey).where(ApiKey.user_id == uid))
    key = generate_api_key()
    session.add(ApiKey(user_id=uid, prefix=key[:10], key_hash=hash_api_key(key)))
    await session.commit()
    base = get_settings().public_base_url.rstrip("/")
    return ConnectOut(has_key=True, key_prefix=key[:10], mcp_url=f"{base}/mcp?api_key={key}")
