"""Ollama LLM client implementation."""

import json
import time
from collections.abc import AsyncIterator

import httpx

from .base import GenerateResult, LLMClient


class OllamaClient(LLMClient):
    """LLM client backed by a local Ollama server."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen2.5-coder:3b",
        embed_model: str = "nomic-embed-text",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.embed_model = embed_model
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(timeout=300.0),
        )

    async def generate(
        self,
        prompt: str,
        *,
        system: str = "",
        max_tokens: int = 1024,
        temperature: float = 0.3,
        json_mode: bool = False,
    ) -> GenerateResult:
        """Generate a completion via Ollama /api/generate."""
        payload: dict = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "num_predict": max_tokens,
                "temperature": temperature,
            },
        }
        if system:
            payload["system"] = system
        if json_mode:
            payload["format"] = "json"

        start = time.perf_counter()
        resp = await self._client.post("/api/generate", json=payload)
        resp.raise_for_status()
        data = resp.json()
        duration = time.perf_counter() - start

        return GenerateResult(
            text=data.get("response", ""),
            prompt_tokens=data.get("prompt_eval_count", 0),
            completion_tokens=data.get("eval_count", 0),
            duration_seconds=duration,
        )

    async def generate_stream(
        self,
        prompt: str,
        *,
        system: str = "",
        max_tokens: int = 1024,
        temperature: float = 0.3,
    ) -> AsyncIterator[str]:
        """Stream tokens from Ollama /api/generate."""
        payload: dict = {
            "model": self.model,
            "prompt": prompt,
            "stream": True,
            "options": {
                "num_predict": max_tokens,
                "temperature": temperature,
            },
        }
        if system:
            payload["system"] = system

        async with self._client.stream(
            "POST", "/api/generate", json=payload
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                token = data.get("response", "")
                if token:
                    yield token
                if data.get("done", False):
                    break

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts via Ollama /api/embed (batch)."""
        if not texts:
            return []
        resp = await self._client.post(
            "/api/embed",
            json={"model": self.embed_model, "input": texts},
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("embeddings", [])

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()

    def __repr__(self) -> str:
        return (
            f"OllamaClient(model={self.model!r}, "
            f"embed_model={self.embed_model!r})"
        )

