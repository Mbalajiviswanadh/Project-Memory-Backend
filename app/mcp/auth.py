"""ASGI middleware that authenticates /mcp requests.

Accepts `Authorization: Bearer <OAuth access token, JWT, or API key>` or `?api_key=<key>`.
Returns RFC 9728 `resource_metadata` in `WWW-Authenticate` on 401 so MCP clients discover OAuth 2.1.
"""
import json
from urllib.parse import parse_qs

from app.core.config import get_settings
from app.mcp.context import current_user
from app.services.auth_service import user_id_from_credential


def _base_from_scope(scope, headers: dict[str, str]) -> str:
    configured = get_settings().public_base_url.rstrip("/")
    if configured and not configured.startswith("http://localhost") and not configured.startswith("http://127.0.0.1"):
        return configured
    proto = headers.get("x-forwarded-proto") or scope.get("scheme", "http")
    host = headers.get("x-forwarded-host") or headers.get("host") or "localhost:8000"
    return f"{proto}://{host}".rstrip("/")


class McpAuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/mcp"):
            return await self.app(scope, receive, send)

        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        token = None
        if headers.get("authorization", "").lower().startswith("bearer "):
            token = headers["authorization"][7:].strip()
        else:
            token = parse_qs(scope["query_string"].decode()).get("api_key", [None])[0]

        user_id = await user_id_from_credential(token) if token else None
        if not user_id:
            base = _base_from_scope(scope, headers)
            www_auth = (
                f'Bearer resource_metadata="{base}/.well-known/oauth-protected-resource", '
                f'scope="mcp:tools"'
            )
            body = json.dumps({"error": "unauthorized"}).encode()
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"www-authenticate", www_auth.encode()),
                ],
            })
            await send({"type": "http.response.body", "body": body})
            return

        reset = current_user.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            current_user.reset(reset)
