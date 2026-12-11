"""LLM client factory and public interface."""

from app.config import Settings

from .api_client import APIClient
from .base import GenerateResult, LLMClient
from .ollama_client import OllamaClient


def create_llm_client(settings: Settings) -> LLMClient:
    """Create an LLM client based on the configured provider."""
    if settings.llm_provider == "ollama":
        return OllamaClient(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            embed_model=settings.ollama_embed_model,
        )
    if settings.llm_provider in ("openai", "anthropic"):
        return APIClient(
            api_key=settings.api_key,
            base_url=settings.api_base_url,
            model=settings.api_model,
            embed_model=settings.api_embed_model,
        )
    raise ValueError(f"Unknown LLM provider: {settings.llm_provider!r}")


__all__ = [
    "APIClient",
    "GenerateResult",
    "LLMClient",
    "OllamaClient",
    "create_llm_client",
]

