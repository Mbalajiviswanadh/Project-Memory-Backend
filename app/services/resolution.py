"""Conflict handling: decide which existing memories a new memory replaces.

Replaced memories are closed (valid_to set), never deleted, so history is preserved.
"""
from pydantic import BaseModel

from app.services.llm import get_llm


class Verdict(BaseModel):
    superseded: list[int] = []   # indexes of old memories that are now outdated or contradicted


PROMPT = """A new memory was just recorded. Decide which OLD memories it makes outdated or contradicts.
Only include an old memory if both cannot be true at the same time now. Related but compatible facts stay.
Return the indexes of the outdated ones, or an empty list."""


async def find_superseded(new_text: str, candidates: list[dict]) -> list[str]:
    if not candidates:
        return []
    listing = "\n".join(f"{i}: {c['text']}" for i, c in enumerate(candidates))
    llm = get_llm().with_structured_output(Verdict)
    verdict = await llm.ainvoke([("system", PROMPT), ("human", f"NEW: {new_text}\n\nOLD:\n{listing}")])
    verdict = verdict if isinstance(verdict, Verdict) else Verdict.model_validate(verdict)
    return [candidates[i]["id"] for i in verdict.superseded if 0 <= i < len(candidates)]
