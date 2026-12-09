"""Turns raw text into atomic memories, entities and relations using a structured LLM call."""
from typing import Literal

from pydantic import BaseModel, Field

from app.services.llm import get_structured_llm

EntityType = Literal["person", "organization", "project", "skill", "tool", "place", "concept", "event"]


class ExtractedEntity(BaseModel):
    name: str
    type: EntityType


class ExtractedRelation(BaseModel):
    subject: str
    predicate: str = Field(description="Short verb phrase in snake_case, e.g. works_as, lives_in, has_pet, prefers")
    object: str


class ExtractedMemory(BaseModel):
    text: str = Field(description="One self-contained sentence. Name the subject explicitly (use the user's name or 'User').")
    kind: Literal["fact", "preference", "event"]
    importance: float = Field(ge=0, le=1, description="0 = trivia, 1 = defining fact about the user")
    entities: list[ExtractedEntity]
    relations: list[ExtractedRelation]


class Extraction(BaseModel):
    user_name: str | None = Field(
        description="The user's personal name if explicitly stated in the text (e.g. 'Kenvissy'), otherwise null."
    )
    memories: list[ExtractedMemory]


SYSTEM_PROMPT = """You extract long-term memory from text written by or about a user.
Rules:
- Output every durable fact, preference, decision, plan, or event. Skip greetings and small talk.
- Split multi-fact inputs into separate atomic memories (one clear claim per memory).
- Use the entity name "User" consistently for the user in `entities` and `relations` (never "The user", "user", "me", or "I").
- If the text states the user's name, set `user_name` to that name AND use "User" as the entity (do NOT create a separate entity node for the user's name or a redundant User -> user relation).
- Reuse exact entity names from the known entities list when referring to the same thing.
- Every memory about a person, place, pet, preference, job, skill, or event should include relevant entities and `snake_case` relations between them.
- Only return an empty `memories` list if the input is purely greetings or small talk."""


async def extract(text: str, *, known_entities: list[dict] | None = None) -> Extraction:
    llm = get_structured_llm(Extraction)
    prompt = SYSTEM_PROMPT
    if known_entities:
        summary = ", ".join(f"{e['name']} ({e['type']})" for e in known_entities[:25])
        prompt += f"\n\nKnown graph entities for this user: {summary}"
    result = await llm.ainvoke([("system", prompt), ("human", text)])
    return result if isinstance(result, Extraction) else Extraction.model_validate(result)
