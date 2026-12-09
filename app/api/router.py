from fastapi import APIRouter

from app.api.routes import auth, connect, graph, memories

api_router = APIRouter(prefix="/api")
for module in (auth, connect, memories, graph):
    api_router.include_router(module.router)
