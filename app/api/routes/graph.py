from fastapi import APIRouter, Depends

from app.api.deps import current_user_id
from app.schemas.graph import GraphOut
from app.services import graph_repo

router = APIRouter(prefix="/graph", tags=["graph"])


@router.get("", response_model=GraphOut)
async def graph(user_id: str = Depends(current_user_id)):
    return await graph_repo.get_graph(user_id)


@router.get("/entities/{key}/memories")
async def entity_memories(key: str, user_id: str = Depends(current_user_id)):
    return await graph_repo.entity_memories(user_id, key)
