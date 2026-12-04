"""Concrete providers: Groq (official `groq` SDK), any OpenAI-compatible API (official `openai` SDK), and mock."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from .base import LLMError, LLMProvider, LLMResult, Message, ModelInfo, ProviderStatus
from .chat_provider import ChatCompletionsProvider


GROQ_DEFAULT_HOST = "https://api.groq.com"


def groq_sdk_base_url(value: str | None) -> str:
    """The groq SDK expects the host only (it prefixes every path with /openai/v1). Accept both forms:
    https://api.groq.com and the OpenAI-compatible https://api.groq.com/openai/v1."""
    # Always explicit: with None the SDK would fall back to the raw GROQ_BASE_URL environment variable.
    if not value or not value.strip():
        return GROQ_DEFAULT_HOST
    url = value.strip().rstrip("/")
    if url.endswith("/openai/v1"):
        url = url[: -len("/openai/v1")]
    return url


class GroqProvider(ChatCompletionsProvider):
    """Groq via its official Python SDK. Endpoint: https://api.groq.com/openai/v1 (SDK default)."""

    name = "groq"
    max_tokens_param = "max_completion_tokens"  # max_tokens is deprecated on Groq

    @classmethod
    def from_settings(cls, settings: Any, client: Any | None = None) -> "GroqProvider":
        if client is None:
            from groq import AsyncGroq

            client = AsyncGroq(
                api_key=settings.groq_api_key.get_secret_value(),
                base_url=groq_sdk_base_url(settings.groq_base_url),
                timeout=settings.llm_timeout_s,
                max_retries=0,  # retries are handled (and logged) by ChatCompletionsProvider
            )
        return cls(
            client=client,
            model=settings.groq_model,
            base_url=groq_sdk_base_url(settings.groq_base_url) + "/openai/v1",
            structured_output=settings.llm_structured_output,
            timeout_s=settings.llm_timeout_s,
            max_retries=settings.llm_max_retries,
            max_retry_wait_s=settings.llm_max_retry_wait_s,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_completion_tokens,
            reasoning_effort=settings.llm_reasoning_effort,
        )


class OpenAICompatibleProvider(ChatCompletionsProvider):
    """Any server implementing the OpenAI Chat Completions API (OpenAI, Ollama, LM Studio, vLLM...)."""

    name = "openai_compatible"
    max_tokens_param = "max_tokens"  # the most widely supported name across compatible servers

    @classmethod
    def from_settings(cls, settings: Any, client: Any | None = None) -> "OpenAICompatibleProvider":
        if client is None:
            from openai import AsyncOpenAI

            key = settings.openai_compat_api_key.get_secret_value() if settings.openai_compat_api_key else "not-needed"
            client = AsyncOpenAI(
                api_key=key,
                base_url=settings.openai_compat_base_url or None,
                timeout=settings.llm_timeout_s,
                max_retries=0,
            )
        return cls(
            client=client,
            model=settings.openai_compat_model,
            base_url=settings.openai_compat_base_url,
            structured_output=settings.llm_structured_output,
            timeout_s=settings.llm_timeout_s,
            max_retries=settings.llm_max_retries,
            max_retry_wait_s=settings.llm_max_retry_wait_s,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_completion_tokens,
            reasoning_effort=settings.llm_reasoning_effort,
        )


class MockProvider(LLMProvider):
    """Demo mode. It never pretends to be a model: agents check `is_mock` and use their deterministic or
    heuristic implementations, and every result produced this way is labelled in the UI."""

    name = "mock"
    is_mock = True

    @property
    def model(self) -> str | None:
        return None

    async def complete(
        self,
        messages: list[Message],
        *,
        schema: type[BaseModel] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResult:
        raise LLMError("not_configured", "Demo mode: no LLM provider is configured, so no model was contacted.")

    async def list_models(self) -> list[ModelInfo]:
        return []

    def status(self) -> ProviderStatus:
        return ProviderStatus(
            provider="mock", model=None, is_mock=True, configured=False,
            notes=["Demo mode: set GROQ_API_KEY and GROQ_MODEL (or an OpenAI-compatible provider) to use a real LLM."],
        )
