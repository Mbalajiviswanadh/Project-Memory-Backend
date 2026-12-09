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
_SELF_ALIASES = frozenset({"user", "the user", "i", "me", "myself", "self"})


def _key(name: str) -> str:
    return " ".join(name.lower().split())


def _canonical_entity(name: str, entity_type: str, known_user_name: str | None) -> dict:
    k = _key(name)
    if k in _SELF_ALIASES or (known_user_name and k == _key(known_user_name)):
        return {"key": "user", "name": known_user_name or "User", "type": "person"}
    return {"key": k, "name": name.strip(), "type": entity_type}


async def _store_memory(
    session,
    user_id: str,
    event_id: uuid.UUID,
    m: ExtractedMemory,
    vector: list[float],
    known_user_name: str | None = None,
) -> uuid.UUID:
    memory = Memory(
        user_id=uuid.UUID(user_id), event_id=event_id, content=m.text, kind=m.kind,
        importance=m.importance, embedding_model=get_spec().model,
    )
    session.add(memory)
    await session.flush()

    entities: dict[str, dict] = {}
    for e in m.entities:
        ent = _canonical_entity(e.name, e.type, known_user_name)
        if ent["key"]:
            entities[ent["key"]] = ent

    relations = []
    for r in m.relations:
        subj = _canonical_entity(r.subject, "person", known_user_name)
        obj = _canonical_entity(r.object, "concept", known_user_name)
        if not subj["key"] or not obj["key"] or subj["key"] == obj["key"]:
            continue  # skip empty endpoints or redundant self-loops
        entities.setdefault(subj["key"], subj)
        entities.setdefault(obj["key"], obj)
        relations.append({"subject": subj["key"], "object": obj["key"], "predicate": r.predicate})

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
            existing_entities = await graph_repo.list_entities(user_id, limit=30)
            user_node = next((e for e in existing_entities if e["key"] == "user"), None)
            known_user_name = user_node["name"] if user_node and user_node["name"] != "User" else None

            extraction = await extract(event.content, known_entities=existing_entities)
            if extraction.user_name and _key(extraction.user_name) not in _SELF_ALIASES:
                known_user_name = extraction.user_name.strip()
                await graph_repo.set_user_entity_name(user_id, known_user_name)

            log.info("Ingest extracted event=%s items=%d user_name=%r", event_id, len(extraction.memories), known_user_name)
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
                await _store_memory(session, user_id, event.id, m, vector, known_user_name)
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
