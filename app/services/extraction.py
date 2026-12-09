"""Turns raw text into atomic memories, entities and relations using a structured LLM call."""
from typing import Literal

from pydantic import BaseModel, Field

from app.services.llm import get_llm

EntityType = Literal["person", "organization", "project", "skill", "tool", "place", "concept", "event"]


class ExtractedEntity(BaseModel):
    name: str
    type: EntityType = "concept"


class ExtractedRelation(BaseModel):
    subject: str
    predicate: str = Field(description="Short verb phrase in snake_case, e.g. works_at, studied, targets_role")
    object: str


class ExtractedMemory(BaseModel):
    text: str = Field(description="One self-contained sentence. No pronouns; name the subject explicitly.")
    kind: Literal["fact", "preference", "event"]
    importance: float = Field(ge=0, le=1, description="0 = trivia, 1 = defining fact about the user")
    entities: list[ExtractedEntity] = []
    relations: list[ExtractedRelation] = []


class Extraction(BaseModel):
    memories: list[ExtractedMemory] = []


SYSTEM_PROMPT = """You extract long-term memory from text written by or about a user.
Rules:
- Output only durable information: facts, preferences, decisions, plans, events. Skip greetings and small talk.
- One claim per memory, written as a complete sentence that makes sense on its own.
- Use the user's name or "The user" as the explicit subject. Never use pronouns.
- List the entities each memory mentions and the relations between them.
- Reuse the same entity name consistently (full name, not nicknames).
- If nothing is worth remembering, return an empty list."""


async def extract(text: str) -> Extraction:
    llm = get_llm().with_structured_output(Extraction)
    result = await llm.ainvoke([("system", SYSTEM_PROMPT), ("human", text)])
    return result if isinstance(result, Extraction) else Extraction.model_validate(result)
