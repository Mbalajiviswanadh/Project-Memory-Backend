"""LLM factory. Provider and model come from env, so switching is a config change."""
from functools import lru_cache

from langchain.chat_models import init_chat_model

from app.core.config import get_settings


@lru_cache
def get_llm():
    s = get_settings()
    return init_chat_model(s.llm_model, model_provider=s.llm_provider, temperature=0)


def get_structured_llm(schema):
    """Return an LLM bound to a Pydantic schema, using strict JSON schema when supported."""
    s = get_settings()
    llm = get_llm()
    if s.llm_provider == "groq" and s.llm_model.startswith("openai/gpt-oss"):
        return llm.with_structured_output(schema, method="json_schema", strict=True)
    return llm.with_structured_output(schema)
