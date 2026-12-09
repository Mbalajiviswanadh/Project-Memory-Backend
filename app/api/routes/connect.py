import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user_id
from app.core.security import generate_api_key, hash_api_key
from app.db.postgres import get_session
from app.models import ApiKey
from app.oauth.router import effective_base_url
from app.schemas.auth import ConnectedClientOut, ConnectOut
from app.services import oauth_service

router = APIRouter(prefix="/connect", tags=["connect"])


async def _build_clients(session: AsyncSession, uid: uuid.UUID, key_row: ApiKey | None) -> list[ConnectedClientOut]:
    oauth_rows = await oauth_service.list_user_connections(session, uid)
    clients = [
        ConnectedClientOut(
            id=str(c.id),
            client_name=c.client_name,
            redirect_host=c.redirect_host,
            scope=c.scope,
            kind="oauth",
            created_at=c.created_at,
            last_used_at=c.last_used_at,
        )
        for c in oauth_rows
    ]
    if key_row is not None:
        clients.append(
            ConnectedClientOut(
                id="api-key",
                client_name=f"API Key ({key_row.prefix}…)",
                redirect_host="URL token",
                scope="mcp:tools",
                kind="api_key",
                created_at=key_row.created_at,
                last_used_at=None,
            )
        )
    return clients


@router.get("", response_model=ConnectOut)
async def status_endpoint(
    request: Request,
    user_id: str = Depends(current_user_id),
    session: AsyncSession = Depends(get_session),
):
    uid = uuid.UUID(user_id)
    row = await session.scalar(select(ApiKey).where(ApiKey.user_id == uid))
    base = effective_base_url(request)
    clients = await _build_clients(session, uid, row)
    return ConnectOut(
        mcp_endpoint=f"{base}/mcp",
        has_key=row is not None,
        key_prefix=row.prefix if row else None,
        clients=clients,
    )


@router.post("", response_model=ConnectOut)
async def generate(
    request: Request,
    user_id: str = Depends(current_user_id),
    session: AsyncSession = Depends(get_session),
):
    """Creates (or replaces) the user's API key. The full link is returned only this once."""
    uid = uuid.UUID(user_id)
    await session.execute(delete(ApiKey).where(ApiKey.user_id == uid))
    key = generate_api_key()
    key_row = ApiKey(user_id=uid, prefix=key[:10], key_hash=hash_api_key(key))
    session.add(key_row)
    await session.commit()
    await session.refresh(key_row)
    base = effective_base_url(request)
    clients = await _build_clients(session, uid, key_row)
    return ConnectOut(
        mcp_endpoint=f"{base}/mcp",
        has_key=True,
        key_prefix=key[:10],
        mcp_url=f"{base}/mcp?api_key={key}",
        clients=clients,
    )


@router.delete("/clients/{connection_id}", status_code=204)
async def disconnect_client(
    connection_id: str,
    user_id: str = Depends(current_user_id),
    session: AsyncSession = Depends(get_session),
):
    uid = uuid.UUID(user_id)
    if connection_id == "api-key":
        await session.execute(delete(ApiKey).where(ApiKey.user_id == uid))
        await session.commit()
        return

    try:
        cid = uuid.UUID(connection_id)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Connected client not found")

    ok = await oauth_service.revoke_connection(session, uid, cid)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Connected client not found")
