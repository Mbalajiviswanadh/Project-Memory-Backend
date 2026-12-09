import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.config import get_settings
from app.db.neo4j import close_driver
from app.db.postgres import init_db
from app.mcp.auth import McpAuthMiddleware
from app.mcp.server import mcp, mcp_app
from app.oauth import router as oauth_router
from app.services import graph_repo


def _configure_logging() -> None:
    app_logger = logging.getLogger("app")
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s [%(name)s] %(message)s"))
        app_logger.addHandler(handler)
    app_logger.setLevel(logging.INFO)
    app_logger.propagate = False
    logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)


_configure_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    await graph_repo.ensure_schema()
    async with mcp.session_manager.run():
        yield
    await close_driver()


settings = get_settings()
app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"],
    expose_headers=["Mcp-Session-Id"],
)


log = logging.getLogger(__name__)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    log.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/")
async def root():
    return {"service": settings.app_name, "status": "ok"}


@app.get("/health")
async def health():
    return {"status": "ok"}


app.include_router(api_router)
app.include_router(oauth_router)
# Mounted last at "/" so /api, /.well-known, /oauth, and /health win; MCP is served at /mcp.
app.mount("/", McpAuthMiddleware(mcp_app))
