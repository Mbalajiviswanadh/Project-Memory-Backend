"""Carries the authenticated user id from the HTTP layer into MCP tool handlers."""
from contextvars import ContextVar

current_user: ContextVar[str | None] = ContextVar("current_user", default=None)


def require_user() -> str:
    user_id = current_user.get()
    if not user_id:
        raise PermissionError("Not authenticated")
    return user_id
