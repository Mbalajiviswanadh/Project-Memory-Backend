"""Remote MCP server. The tool descriptions are what teach the LLM when to save and recall."""
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from app.db.postgres import SessionLocal
from app.mcp.context import require_user
from app.services import memory_service, retrieval

mcp = MCPServer("ProjectMemory")


@mcp.tool()
async def add_memory(content: str) -> str:
    """Save something worth remembering about the user across conversations.

    Call this whenever the user shares a stable fact about themselves, a preference, a decision,
    a goal, or something that happened. Write `content` as clear, self-contained sentences.
    Do not save greetings, passwords, or secrets."""
    await memory_service.submit_content(require_user(), content, source="mcp")
    return "Saved."


@mcp.tool()
async def get_context(query: str) -> str:
    """Fetch what is already known about the user that is relevant to `query`.

    Call this at the start of a conversation and whenever the user's request could depend on
    their background, preferences, projects or history."""
    memories = await retrieval.search(require_user(), query, limit=8)
    return retrieval.build_context_block(memories)


@mcp.tool()
async def search_memory(query: str, limit: int = 8) -> list[dict]:
    """Search saved memories and return them with ids, text, dates and relevance scores."""
    results = await retrieval.search(require_user(), query, limit=min(limit, 20))
    return [{"id": r["id"], "text": r["text"], "kind": r["kind"], "date": r["created_at"][:10]} for r in results]


@mcp.tool()
async def forget_memory(memory_id: str) -> str:
    """Permanently delete one memory by id (use search_memory to find the id). Only when the user asks."""
    async with SessionLocal() as session:
        ok = await memory_service.forget_memory(session, require_user(), memory_id)
    return "Forgotten." if ok else "Memory not found."


# Built once at import so the lifespan in main.py can run its session manager.
mcp_app = mcp.streamable_http_app(
    stateless_http=True,
    json_response=True,
    # Tunnel and production hostnames differ from localhost; requests are authenticated by token instead.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)
