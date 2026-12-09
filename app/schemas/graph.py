from pydantic import BaseModel


class GraphNode(BaseModel):
    id: str
    name: str
    type: str
    weight: int


class GraphLink(BaseModel):
    source: str
    target: str
    label: str


class GraphOut(BaseModel):
    nodes: list[GraphNode]
    links: list[GraphLink]
