"""Unit tests for Phase 0 setup, config, and LLM client."""

import pytest
from app.config import Settings, get_settings
from app.llm import LLMClient, OllamaClient, create_llm_client
from app.llm.base import GenerateResult


def test_settings_defaults():
    settings = get_settings()
    assert settings.llm_provider in ("ollama", "openai", "anthropic")
    assert settings.ollama_base_url.startswith("http")
    assert settings.max_files == 500
    assert settings.max_repo_size_mb == 50


def test_create_llm_client_ollama():
    settings = Settings(llm_provider="ollama")
    client = create_llm_client(settings)
    assert isinstance(client, OllamaClient)
    assert isinstance(client, LLMClient)


def test_generate_result_dataclass():
    res = GenerateResult(
        text="Hello world",
        prompt_tokens=10,
        completion_tokens=5,
        duration_seconds=1.2,
    )
    assert res.text == "Hello world"
    assert res.prompt_tokens == 10
    assert res.completion_tokens == 5
    assert res.duration_seconds == 1.2

