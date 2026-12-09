"""Run with: uv run arq app.workers.tasks.WorkerSettings   (needs INGEST_MODE=queue on the API)."""
import uuid

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.db.postgres import init_db
from app.services import graph_repo
from app.services.ingest import ingest_event


async def process_event(ctx, event_id: str) -> None:
    await ingest_event(uuid.UUID(event_id))


async def startup(ctx) -> None:
    await init_db()
    await graph_repo.ensure_schema()


class WorkerSettings:
    functions = [process_event]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_tries = 3
