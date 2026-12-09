"""ASGI middleware that authenticates /mcp requests.

Accepts `Authorization: Bearer <api key or JWT>` or, for connectors that only take a URL,
`?api_key=<key>`. Replace with full OAuth 2.1 (PKCE + dynamic client registration) later.
"""
import json
from urllib.parse import parse_qs

from app.mcp.context import current_user
from app.services.auth_service import user_id_from_credential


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
            body = json.dumps({"error": "unauthorized"}).encode()
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
            await send({"type": "http.response.body", "body": body})
            return

        reset = current_user.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            current_user.reset(reset)
