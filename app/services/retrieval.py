"""Read path: vector search -> graph expansion -> ranking -> compact context block."""
from app.services import graph_repo
from app.services.embeddings import embed_text


def _rank(hit: dict) -> float:
    return hit["score"] * 0.8 + (hit.get("importance") or 0.5) * 0.2


async def search(user_id: str, query: str, limit: int = 8) -> list[dict]:
    vector = await embed_text(query)
    hits = [h for h in await graph_repo.vector_search(user_id, vector, k=limit) if h["valid"]]
    hits.sort(key=_rank, reverse=True)

    related = await graph_repo.related_memories(user_id, [h["id"] for h in hits[:3]], limit=max(limit // 2, 2))
    for r in related:
        r["related"] = True
    return hits[:limit] + related


def build_context_block(memories: list[dict]) -> str:
    """Short, dated, de-duplicated text the LLM can drop straight into its answer."""
    if not memories:
        return "No relevant memories found."
    lines = [f"- ({m['created_at'][:10]}) {m['text']}" for m in memories]
    return "Known about this user:\n" + "\n".join(lines)
