"""Application-level operations shared by the REST API and the MCP tools."""
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.postgres import SessionLocal
from app.models import Memory
from app.models.memory import Event
from app.services import graph_repo
from app.services.dispatcher import dispatch_ingest


async def submit_content(user_id: str, content: str, source: str) -> uuid.UUID:
    """Store the raw input, return immediately, and process in the background."""
    async with SessionLocal() as session:
        event = Event(user_id=uuid.UUID(user_id), content=content, source=source)
        session.add(event)
        await session.commit()
        event_id = event.id
    await dispatch_ingest(event_id)
    return event_id


async def list_memories(session: AsyncSession, user_id: str, q: str | None, limit: int) -> list[Memory]:
    stmt = select(Memory).where(Memory.user_id == uuid.UUID(user_id))
    if q:
        stmt = stmt.where(Memory.content.ilike(f"%{q}%"))
    stmt = stmt.order_by(Memory.created_at.desc()).limit(limit)
    return list((await session.execute(stmt)).scalars())


async def forget_memory(session: AsyncSession, user_id: str, memory_id: str) -> bool:
    result = await session.execute(
        delete(Memory).where(Memory.id == uuid.UUID(memory_id), Memory.user_id == uuid.UUID(user_id))
    )
    await session.commit()
    await graph_repo.delete_memory(user_id, memory_id)
    return result.rowcount > 0
