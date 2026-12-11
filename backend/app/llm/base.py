"""Abstract base class for LLM clients."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass
class GenerateResult:
    """Result from a generate() call with timing metadata."""

    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_seconds: float = 0.0


class LLMClient(ABC):
    """Swappable interface for LLM providers.

    Implementations: OllamaClient (local), APIClient (OpenAI / Anthropic).
    Selected via LLM_PROVIDER in .env.
    """

    @abstractmethod
    async def generate(
        self,
        prompt: str,
        *,
        system: str = "",
        max_tokens: int = 1024,
        temperature: float = 0.3,
        json_mode: bool = False,
    ) -> GenerateResult:
        """Generate a completion for the given prompt."""
        ...

    @abstractmethod
    async def generate_stream(
        self,
        prompt: str,
        *,
        system: str = "",
        max_tokens: int = 1024,
        temperature: float = 0.3,
    ) -> AsyncIterator[str]:
        """Stream a completion token by token."""
        ...

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts. Returns one vector per text."""
        ...

    @abstractmethod
    async def close(self) -> None:
        """Clean up resources (e.g., close HTTP connections)."""
        ...

