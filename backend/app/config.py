"""Application configuration loaded from environment variables."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


# Resolve .env from project root (two levels up from this file)
_ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"


class Settings(BaseSettings):
    """Settings loaded from .env file and environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM Provider
    llm_provider: Literal["ollama", "openai", "anthropic"] = "ollama"

    # Ollama settings
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:3b"
    ollama_embed_model: str = "nomic-embed-text"

    # Optional API provider
    api_key: str = ""
    api_base_url: str = ""
    api_model: str = ""
    api_embed_model: str = ""

    # Analysis caps
    max_files: int = 500
    max_repo_size_mb: int = 50
    max_file_size_mb: int = 1
    clone_timeout_seconds: int = 60
    linter_timeout_seconds: int = 30
    max_summarized_files: int = 5
    max_issues_to_explain: int = 10


def get_settings() -> Settings:
    """Create a Settings instance (reads .env on each call)."""
    return Settings()

