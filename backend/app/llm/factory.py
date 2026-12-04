"""Builds the configured provider. Agents only ever see the LLMProvider interface."""
from __future__ import annotations

import logging
from functools import lru_cache

from app.core.config import Settings, get_settings

from .base import LLMProvider
from .providers import GroqProvider, MockProvider, OpenAICompatibleProvider

log = logging.getLogger(__name__)


def build_provider(settings: Settings) -> LLMProvider:
    choice = settings.llm_provider
    if choice == "auto":
        if settings.groq_api_key and settings.groq_api_key.get_secret_value():
            choice = "groq"
        elif settings.openai_compat_base_url or settings.openai_compat_api_key:
            choice = "openai_compatible"
        else:
            choice = "mock"

    if choice == "groq":
        if not settings.groq_api_key or not settings.groq_api_key.get_secret_value():
            log.warning("LLM_PROVIDER=groq but GROQ_API_KEY is empty: falling back to demo mode.")
            return MockProvider()
        provider: LLMProvider = GroqProvider.from_settings(settings)
    elif choice == "openai_compatible":
        provider = OpenAICompatibleProvider.from_settings(settings)
    else:
        provider = MockProvider()
    log.info("LLM provider: %s (model: %s)", provider.name, provider.model or "-")
    return provider


@lru_cache
def get_provider() -> LLMProvider:
    return build_provider(get_settings())
