"""Standalone test for embedding provider, API key, model, and vector dimensions.

Usage (from backend/):
    uv run python scripts/test_embeddings.py
    uv run python scripts/test_embeddings.py --provider gemini --model gemini-embedding-001 --dim 768
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv

load_dotenv(BACKEND_DIR / ".env")

from app.core.config import get_settings


async def run_test(provider: str, model: str, dim: int, text: str) -> int:
    print(f"Testing Embeddings: provider={provider!r}, model={model!r}, expected_dim={dim}\n")

    t0 = time.perf_counter()
    try:
        if provider == "local":
            from langchain_huggingface import HuggingFaceEmbeddings

            emb = HuggingFaceEmbeddings(model_name=model, encode_kwargs={"normalize_embeddings": True})
            vec = await asyncio.to_thread(emb.embed_query, text)
        elif provider == "gemini":
            if not (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")):
                raise RuntimeError("Missing GOOGLE_API_KEY or GEMINI_API_KEY in .env")
            from langchain_google_genai import GoogleGenerativeAIEmbeddings

            emb = GoogleGenerativeAIEmbeddings(model=model, output_dimensionality=dim)
            vec = await emb.aembed_query(text)
        else:
            raise ValueError(f"Unknown embedding provider: {provider}")

        ms = (time.perf_counter() - t0) * 1000
        if len(vec) != dim:
            print(
                f"[FAIL] embeddings ({ms:6.0f} ms) - dimension mismatch: got {len(vec)}, expected {dim}"
            )
            return 1

        preview = [round(v, 5) for v in vec[:5]]
        print(f"[PASS] embeddings ({ms:6.0f} ms) - dim={len(vec)}, sample={preview}")
        return 0
    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000
        print(f"[FAIL] embeddings ({ms:6.0f} ms) - {type(exc).__name__}: {exc}")
        return 1


def parse_args() -> argparse.Namespace:
    s = get_settings()
    parser = argparse.ArgumentParser(description="Test embedding provider, key, and vector dimension.")
    parser.add_argument("--provider", default=s.embedding_provider, choices=["local", "gemini"])
    parser.add_argument("--model", default=s.embedding_model, help="Override EMBEDDING_MODEL from .env")
    parser.add_argument("--dim", type=int, default=s.embedding_dim, help="Expected vector dimension")
    parser.add_argument(
        "--text",
        default="Kenvis prefers iced matcha and plays badminton on Saturdays.",
        help="Sample text to embed.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    return asyncio.run(run_test(args.provider, args.model, args.dim, args.text))


if __name__ == "__main__":
    raise SystemExit(main())
