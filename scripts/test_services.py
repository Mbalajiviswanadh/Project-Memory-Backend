"""Connectivity & smoke tests for ProjectMemory backend services.

Usage (from backend/):
    uv run python scripts/test_services.py
    uv run python scripts/test_services.py --only groq redis
    uv run python scripts/test_services.py --all
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv

load_dotenv(BACKEND_DIR / ".env")

from app.core.config import get_settings


async def test_postgres() -> str:
    """Verify PostgreSQL connectivity with SELECT 1."""
    from sqlalchemy import text

    from app.db.postgres import engine

    try:
        async with engine.connect() as conn:
            val = await conn.scalar(text("SELECT 1"))
        return f"SELECT 1 -> {val}"
    finally:
        await engine.dispose()


async def test_neo4j() -> str:
    """Verify Neo4j connectivity and credentials."""
    import os

    from neo4j import AsyncGraphDatabase

    from app.db.neo4j import _build_driver_kwargs, close_driver, get_driver

    settings = get_settings()
    database = os.getenv("NEO4J_DATABASE") or None
    driver = get_driver()
    try:
        try:
            await driver.verify_connectivity()
        except Exception as exc:
            # neo4j+s:// wraps underlying routing/TLS/auth errors in "Unable to retrieve routing information".
            # Probe direct bolt+s:// to surface the exact underlying error.
            if settings.neo4j_uri.startswith("neo4j+s://"):
                direct_uri = settings.neo4j_uri.replace("neo4j+s://", "bolt+s://", 1)
                resolved_uri, kwargs = _build_driver_kwargs(direct_uri)
                direct_driver = AsyncGraphDatabase.driver(
                    resolved_uri, auth=(settings.neo4j_user, settings.neo4j_password), **kwargs
                )
                try:
                    await direct_driver.verify_connectivity()
                except Exception as direct_exc:
                    raise RuntimeError(
                        f"{exc} | direct {direct_uri}: {type(direct_exc).__name__}: {direct_exc}"
                    ) from exc
                else:
                    raise RuntimeError(
                        f"{exc} (Note: direct {direct_uri} succeeded — routing over neo4j+s:// failed)"
                    ) from exc
                finally:
                    await direct_driver.close()
            raise

        async with driver.session(database=database) as session:
            result = await session.run("RETURN 1 AS ok")
            record = await result.single()
        return f"RETURN 1 -> {record['ok'] if record else None}"
    finally:
        await close_driver()


async def test_redis() -> str:
    """Verify Redis connectivity with PING."""
    import redis.asyncio as aioredis

    settings = get_settings()
    client = aioredis.from_url(settings.redis_url, socket_connect_timeout=5)
    try:
        pong = await client.ping()
        return f"PING -> {pong}"
    finally:
        await client.aclose()


async def test_groq() -> str:
    """Verify configured LLM (Groq) responds to a minimal prompt."""
    from app.services.llm import get_llm

    settings = get_settings()
    llm = get_llm()
    response = await llm.ainvoke("Reply with a single word: OK")
    content = str(getattr(response, "content", response)).strip().replace("\n", " ")
    return f"{settings.llm_provider}/{settings.llm_model} -> {content[:80]!r}"


async def test_embeddings() -> str:
    """Verify embedding provider returns a vector of the configured dimension."""
    from app.services.embeddings import embed_text

    settings = get_settings()
    vec = await embed_text("ProjectMemory connectivity check")
    return f"{settings.embedding_provider}/{settings.embedding_model} -> dim={len(vec)} (expected {settings.embedding_dim})"


CHECKS: dict[str, Callable[[], Awaitable[str]]] = {
    "postgres": test_postgres,
    "neo4j": test_neo4j,
    "redis": test_redis,
    "groq": test_groq,
    "embeddings": test_embeddings,
}
DEFAULT_CHECKS = ["postgres", "neo4j", "redis", "groq"]


async def run_checks(selected: list[str]) -> int:
    """Run selected checks sequentially and print a summary."""
    failures = 0
    for name in selected:
        fn = CHECKS[name]
        start = time.perf_counter()
        try:
            detail = await fn()
            elapsed_ms = (time.perf_counter() - start) * 1000
            print(f"[PASS] {name:<10} ({elapsed_ms:6.0f} ms) - {detail}")
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000
            failures += 1
            print(f"[FAIL] {name:<10} ({elapsed_ms:6.0f} ms) - {type(exc).__name__}: {exc}")

    print(f"\nSummary: {len(selected) - failures}/{len(selected)} passed")
    return 1 if failures else 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Test backend service connections.")
    parser.add_argument(
        "--only",
        nargs="+",
        choices=list(CHECKS.keys()),
        help="Run only the specified checks.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Include embeddings check (may download local HuggingFace model on first run).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.only:
        selected = args.only
    elif args.all:
        selected = list(CHECKS.keys())
    else:
        selected = DEFAULT_CHECKS
    return asyncio.run(run_checks(selected))


if __name__ == "__main__":
    raise SystemExit(main())
