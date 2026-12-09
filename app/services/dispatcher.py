"""Hands an event to the ingestion pipeline, inline or through the arq queue."""
import asyncio
import uuid

from app.core.config import get_settings

_background: set[asyncio.Task] = set()  # keep references so tasks are not garbage collected


async def dispatch_ingest(event_id: uuid.UUID) -> None:
    if get_settings().ingest_mode == "queue":
        from arq import create_pool
        from arq.connections import RedisSettings

        pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
        await pool.enqueue_job("process_event", str(event_id))
        await pool.aclose()
        return

    from app.services.ingest import ingest_event

    task = asyncio.create_task(ingest_event(event_id))
    _background.add(task)
    task.add_done_callback(_background.discard)
