"""Inspect recent ingestion events and Postgres/Neo4j counts (optionally reprocess stuck events).

Usage (from backend/):
    uv run python scripts/check_events.py
    uv run python scripts/check_events.py --reprocess
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv

load_dotenv(BACKEND_DIR / ".env")

logging.getLogger("app").setLevel(logging.INFO)
if not logging.getLogger("app").handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(levelname)s [%(name)s] %(message)s"))
    logging.getLogger("app").addHandler(_h)

from sqlalchemy import func, select

from app.db.neo4j import close_driver, get_driver
from app.db.postgres import SessionLocal, engine
from app.models import Event, Memory, OAuthConnection, User
from app.services import graph_repo
from app.services.ingest import ingest_event


async def neo4j_counts() -> dict[str, int]:
    async with get_driver().session() as session:
        mem = await (await session.run("MATCH (m:Memory) RETURN count(m) AS c")).single()
        ent = await (await session.run("MATCH (e:Entity) RETURN count(e) AS c")).single()
        rel = await (await session.run("MATCH ()-[r:RELATES]->() RETURN count(r) AS c")).single()
    return {
        "memories": mem["c"] if mem else 0,
        "entities": ent["c"] if ent else 0,
        "relations": rel["c"] if rel else 0,
    }


async def run(reprocess: bool, fix_graph: bool, user_name: str | None) -> int:
    try:
        async with SessionLocal() as session:
            users = await session.scalar(select(func.count()).select_from(User))
            events_count = await session.scalar(select(func.count()).select_from(Event))
            memories_count = await session.scalar(select(func.count()).select_from(Memory))
            conns_count = await session.scalar(select(func.count()).select_from(OAuthConnection))

            print(
                f"Postgres -> users={users}, events={events_count}, "
                f"memories={memories_count}, oauth_connections={conns_count}"
            )
            try:
                nc = await neo4j_counts()
                print(
                    f"Neo4j    -> memories={nc['memories']}, "
                    f"entities={nc['entities']}, relations={nc['relations']}\n"
                )
            except Exception as exc:
                print(f"Neo4j    -> unavailable ({type(exc).__name__}: {exc})\n")

            rows = await session.scalars(
                select(Event).order_by(Event.created_at.desc()).limit(20)
            )
            events = list(rows)
            if not events:
                print("No events recorded yet.")
                return 0

            print("Recent events:")
            pending_reprocess = []
            for e in events:
                mem_for_event = await session.scalar(
                    select(func.count()).select_from(Memory).where(Memory.event_id == e.id)
                )
                preview = e.content.replace("\n", " ")[:60]
                print(
                    f"- {e.created_at.isoformat()} | source={e.source:<6} | "
                    f"status={e.status:<10} | stored={mem_for_event} | content={preview!r}"
                )
                if e.error:
                    print(f"  ERROR: {e.error}")
                if (mem_for_event or 0) == 0:
                    pending_reprocess.append(e)

            if fix_graph:
                user_ids = {str(e.user_id) for e in events}
                for uid in user_ids:
                    if user_name:
                        await graph_repo.set_user_entity_name(uid, user_name)
                    else:
                        await graph_repo.merge_entity_into_user(uid, "the user")
                print("\nMerged duplicate user aliases in Neo4j.")

            if reprocess and pending_reprocess:
                await graph_repo.ensure_schema()
                for target in reversed(pending_reprocess):
                    print(f"\nReprocessing event {target.id}...")
                    await ingest_event(target.id)
                session.expire_all()
                nc = await neo4j_counts()
                new_total = await session.scalar(select(func.count()).select_from(Memory))
                print(
                    f"\nAfter reprocess -> Postgres memories={new_total}, "
                    f"Neo4j memories={nc['memories']}, entities={nc['entities']}, relations={nc['relations']}"
                )
        return 0
    finally:
        await close_driver()
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect Postgres/Neo4j state and recent events.")
    parser.add_argument("--reprocess", action="store_true", help="Re-run ingestion locally on all 0-memory events.")
    parser.add_argument("--fix-graph", action="store_true", help="Merge duplicate 'the user'/name nodes into canonical user node.")
    parser.add_argument("--user-name", default=None, help="Canonical display name for the user node (e.g. Kenvissy).")
    args = parser.parse_args()
    return asyncio.run(run(args.reprocess, args.fix_graph, args.user_name))


if __name__ == "__main__":
    raise SystemExit(main())
