"""All configuration lives here and is read from environment variables / .env."""
from functools import lru_cache
from typing import Literal

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# Export .env values to os.environ so LangChain providers can find their API keys.
load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "ProjectMemory"
    public_base_url: str = "http://localhost:8000"
    cors_origins: list[str] = ["http://localhost:5173"]
    jwt_secret: str = "change-me"
    jwt_expire_minutes: int = 60 * 24 * 7

    database_url: str = "postgresql+asyncpg://pm:pm@localhost:5432/projectmemory"
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "projectmemory"
    redis_url: str = "redis://localhost:6379"

    ingest_mode: Literal["inline", "queue"] = "inline"

    llm_provider: str = "groq"
    llm_model: str = "llama-3.3-70b-versatile"

    embedding_provider: Literal["local", "gemini"] = "local"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384

    dedupe_threshold: float = 0.95
    conflict_threshold: float = 0.80


@lru_cache
def get_settings() -> Settings:
    return Settings()
