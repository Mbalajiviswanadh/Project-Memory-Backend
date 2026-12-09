"""Ingestion pipeline: raw event -> extracted memories -> dedupe -> conflict check -> stores."""
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import update

from app.core.config import get_settings
from app.db.postgres import SessionLocal
from app.models import Event, Memory
from app.services import graph_repo
from app.services.embeddings import embed_text, get_spec
from app.services.extraction import ExtractedMemory, extract
from app.services.resolution import find_superseded

log = logging.getLogger(__name__)


def _key(name: str) -> str:
    return " ".join(name.lower().split())


async def _store_memory(session, user_id: str, event_id: uuid.UUID, m: ExtractedMemory, vector: list[float]) -> uuid.UUID:
    memory = Memory(
        user_id=uuid.UUID(user_id), event_id=event_id, content=m.text, kind=m.kind,
        importance=m.importance, embedding_model=get_spec().model,
    )
    session.add(memory)
    await session.flush()

    entities = {_key(e.name): {"key": _key(e.name), "name": e.name, "type": e.type} for e in m.entities}
    relations = []
    for r in m.relations:
        for name in (r.subject, r.object):  # make sure relation endpoints exist as nodes
            entities.setdefault(_key(name), {"key": _key(name), "name": name, "type": "concept"})
        relations.append({"subject": _key(r.subject), "object": _key(r.object), "predicate": r.predicate})

    await graph_repo.add_memory(
        user_id, str(memory.id), m.text, m.kind, m.importance, vector, list(entities.values()), relations
    )
    return memory.id


async def ingest_event(event_id: uuid.UUID) -> None:
    s = get_settings()
    async with SessionLocal() as session:
        event = await session.get(Event, event_id)
        if event is None:
            return
        user_id = str(event.user_id)
        event.status = "processing"
        await session.commit()

        stage = "extract"
        try:
            log.info("Ingest started event=%s chars=%d", event_id, len(event.content))
            extraction = await extract(event.content)
            log.info("Ingest extracted event=%s items=%d", event_id, len(extraction.memories))
            stored = 0
            for m in extraction.memories:
                stage = "embed"
                vector = await embed_text(m.text)

                stage = "vector_search"
                similar = await graph_repo.vector_search(user_id, vector, k=5)
                similar = [x for x in similar if x["valid"]]

                if similar and similar[0]["score"] >= s.dedupe_threshold:
                    continue  # already known

                stage = "conflict_check"
                candidates = [x for x in similar if x["score"] >= s.conflict_threshold]
                outdated = await find_superseded(m.text, candidates)

                stage = "store"
                await _store_memory(session, user_id, event.id, m, vector)
                stored += 1
                for old_id in outdated:
                    await session.execute(
                        update(Memory).where(Memory.id == uuid.UUID(old_id)).values(valid_to=datetime.now(timezone.utc))
                    )
                    await graph_repo.close_memory(user_id, old_id)

            event.status = "done"
            log.info("Ingest done event=%s extracted=%d stored=%d", event_id, len(extraction.memories), stored)
        except Exception as exc:  # noqa: BLE001 - recorded on the event for debugging
            log.exception("Ingestion failed event=%s stage=%s: %s", event_id, stage, exc)
            event.status, event.error = "failed", f"[{stage}] {type(exc).__name__}: {exc}"[:2000]
        await session.commit()
