"""Standalone test for LLM API key, chat completion, and structured memory extraction.

Usage (from backend/):
    uv run python scripts/test_llm.py
    uv run python scripts/test_llm.py --model openai/gpt-oss-20b
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv

load_dotenv(BACKEND_DIR / ".env")

from langchain.chat_models import init_chat_model

from app.core.config import get_settings
from app.services.extraction import SYSTEM_PROMPT, Extraction
from app.services.llm import get_structured_llm


async def run_test(provider: str, model: str, text: str) -> int:
    print(f"Testing LLM: provider={provider!r}, model={model!r}\n")

    llm = init_chat_model(model, model_provider=provider, temperature=0)

    # 1. Basic chat completion check
    t0 = time.perf_counter()
    try:
        reply = await llm.ainvoke("Reply with a single word: OK")
        ms = (time.perf_counter() - t0) * 1000
        content = str(getattr(reply, "content", reply)).strip().replace("\n", " ")
        print(f"[PASS] chat       ({ms:6.0f} ms) - {content[:100]!r}")
    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000
        print(f"[FAIL] chat       ({ms:6.0f} ms) - {type(exc).__name__}: {exc}")
        return 1

    # 2. Structured output check (matches production extraction.py)
    t1 = time.perf_counter()
    try:
        s = get_settings()
        if provider == s.llm_provider and model == s.llm_model:
            structured = get_structured_llm(Extraction)
        elif provider == "groq" and model.startswith("openai/gpt-oss"):
            structured = llm.with_structured_output(Extraction, method="json_schema", strict=True)
        else:
            structured = llm.with_structured_output(Extraction)
        raw = await structured.ainvoke([("system", SYSTEM_PROMPT), ("human", text)])
        result = raw if isinstance(raw, Extraction) else Extraction.model_validate(raw)
        ms = (time.perf_counter() - t1) * 1000
        print(f"[PASS] structured ({ms:6.0f} ms) - extracted {len(result.memories)} memory item(s)")
        for i, m in enumerate(result.memories, 1):
            print(f"       {i}. [{m.kind}] {m.text}")
            if m.entities:
                print(f"          entities: {[(e.name, e.type) for e in m.entities]}")
            if m.relations:
                print(f"          relations: {[(r.subject, r.predicate, r.object) for r in m.relations]}")
        return 0
    except Exception as exc:
        ms = (time.perf_counter() - t1) * 1000
        print(f"[FAIL] structured ({ms:6.0f} ms) - {type(exc).__name__}: {exc}")
        return 1


def parse_args() -> argparse.Namespace:
    s = get_settings()
    parser = argparse.ArgumentParser(description="Test LLM key & structured extraction.")
    parser.add_argument("--provider", default=s.llm_provider, help="Override LLM_PROVIDER from .env")
    parser.add_argument("--model", default=s.llm_model, help="Override LLM_MODEL from .env")
    parser.add_argument(
        "--text",
        default="I am building ProjectMemory using FastAPI, PostgreSQL, and Neo4j.",
        help="Sample text for structured extraction.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    return asyncio.run(run_test(args.provider, args.model, args.text))


if __name__ == "__main__":
    raise SystemExit(main())
