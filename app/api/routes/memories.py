from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user_id
from app.db.postgres import get_session
from app.schemas.memory import MemoryCreate, MemoryOut
from app.services import memory_service

router = APIRouter(prefix="/memories", tags=["memories"])


@router.get("", response_model=list[MemoryOut])
async def list_memories(
    q: str | None = None,
    limit: int = Query(50, le=200),
    user_id: str = Depends(current_user_id),
    session: AsyncSession = Depends(get_session),
):
    rows = await memory_service.list_memories(session, user_id, q, limit)
    return [
        MemoryOut(id=str(m.id), content=m.content, kind=m.kind, importance=m.importance,
                  valid=m.valid_to is None, created_at=m.created_at)
        for m in rows
    ]


@router.post("", status_code=202)
async def add_memory(body: MemoryCreate, user_id: str = Depends(current_user_id)):
    event_id = await memory_service.submit_content(user_id, body.content, source="portal")
    return {"event_id": str(event_id), "status": "processing"}


@router.delete("/{memory_id}", status_code=204)
async def forget(memory_id: str, user_id: str = Depends(current_user_id), session: AsyncSession = Depends(get_session)):
    if not await memory_service.forget_memory(session, user_id, memory_id):
        raise HTTPException(404, "Memory not found")
