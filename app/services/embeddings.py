"""Embedding factory with a per-model index identity.

Vectors from different models are not comparable, so every model/dimension pair gets
its own Neo4j property and vector index. Switching models never corrupts old data.
"""
import asyncio
import logging
import os
import re
from dataclasses import dataclass
from functools import lru_cache

from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmbeddingSpec:
    model: str
    dim: int
    slug: str

    @property
    def index_name(self) -> str:
        return f"memory_{self.slug}_{self.dim}"

    @property
    def property_name(self) -> str:
        return f"emb_{self.slug}_{self.dim}"


@lru_cache
def get_spec() -> EmbeddingSpec:
    s = get_settings()
    slug = re.sub(r"[^a-z0-9]+", "_", f"{s.embedding_provider}_{s.embedding_model}".lower()).strip("_")
    return EmbeddingSpec(model=s.embedding_model, dim=s.embedding_dim, slug=slug[:60])


@lru_cache
def _get_embeddings():
    s = get_settings()
    if s.embedding_provider == "local":
        from langchain_huggingface import HuggingFaceEmbeddings

        return HuggingFaceEmbeddings(model_name=s.embedding_model, encode_kwargs={"normalize_embeddings": True})
    if s.embedding_provider == "gemini":
        if not (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")):
            raise RuntimeError("Missing GOOGLE_API_KEY or GEMINI_API_KEY for EMBEDDING_PROVIDER=gemini")
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        return GoogleGenerativeAIEmbeddings(model=s.embedding_model, output_dimensionality=s.embedding_dim)
    raise ValueError(f"Unknown embedding provider: {s.embedding_provider}")


async def embed_text(text: str) -> list[float]:
    """Embed text using the configured provider, with clear error reporting."""
    s = get_settings()
    try:
        emb = _get_embeddings()
        if hasattr(emb, "aembed_query"):
            return await emb.aembed_query(text)
        return await asyncio.to_thread(emb.embed_query, text)
    except Exception as exc:
        log.error("Embedding failed (provider=%s, model=%s): %s", s.embedding_provider, s.embedding_model, exc)
        raise
