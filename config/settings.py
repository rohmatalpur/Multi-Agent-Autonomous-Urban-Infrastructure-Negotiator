"""
Application settings using Pydantic BaseSettings.
All values loaded from environment variables or .env file.
"""
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # OpenAI
    openai_api_key: str = Field(default="", description="OpenAI API key")

    # LangSmith
    langchain_tracing_v2: bool = Field(default=True)
    langchain_api_key: str = Field(default="")
    langchain_project: str = Field(default="auin-urban-negotiator")
    langchain_endpoint: str = Field(default="https://api.smith.langchain.com")

    # Database
    postgres_url: str = Field(
        default="postgresql://auin_user:password@localhost:5432/auin_db"
    )
    postgres_host: str = Field(default="localhost")
    postgres_port: int = Field(default=5432)
    postgres_db: str = Field(default="auin_db")
    postgres_user: str = Field(default="auin_user")
    postgres_password: str = Field(default="auin123")

    # LLM
    llm_model: str = Field(default="gpt-4o")
    llm_temperature: float = Field(default=0.1)
    llm_max_tokens: int = Field(default=4096)
    embedding_model: str = Field(default="text-embedding-3-small")

    # Application
    app_env: Literal["development", "staging", "production"] = Field(
        default="development"
    )
    log_level: str = Field(default="INFO")
    api_host: str = Field(default="0.0.0.0")
    api_port: int = Field(default=8000)

    # RBAC
    secret_key: str = Field(default="change-me-in-production")

    # Negotiation
    max_negotiation_rounds: int = Field(default=3)
    deadlock_threshold: float = Field(default=0.05)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings singleton."""
    return Settings()


settings = get_settings()
