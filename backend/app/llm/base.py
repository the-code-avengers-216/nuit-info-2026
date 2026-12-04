"""Provider-independent LLM interface used by every agent."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def add(self, other: "TokenUsage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.total_tokens += other.total_tokens


@dataclass
class LLMResult:
    text: str
    data: dict[str, Any] | None
    usage: TokenUsage
    model: str
    provider: str
    is_mock: bool = False
    request_id: str | None = None


@dataclass
class ModelInfo:
    id: str
    active: bool | None = None
    context_window: int | None = None
    owned_by: str | None = None


class LLMError(Exception):
    """An error with a stable code and a message safe to show to users."""

    def __init__(self, code: str, user_message: str, *, retryable: bool = False, status: int | None = None):
        super().__init__(user_message)
        self.code = code
        self.user_message = user_message
        self.retryable = retryable
        self.status = status


Message = dict[str, str]


@dataclass
class ProviderStatus:
    provider: str
    model: str | None
    is_mock: bool
    configured: bool
    base_url: str | None = None
    notes: list[str] = field(default_factory=list)


class LLMProvider(ABC):
    name: str = "base"
    is_mock: bool = False

    @property
    @abstractmethod
    def model(self) -> str | None: ...

    @abstractmethod
    async def complete(
        self,
        messages: list[Message],
        *,
        schema: type[BaseModel] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResult: ...

    @abstractmethod
    async def list_models(self) -> list[ModelInfo]: ...

    @abstractmethod
    def status(self) -> ProviderStatus: ...

    async def test_connection(self) -> dict[str, Any]:
        """Send a tiny request and report latency/usage. Raises LLMError on failure."""
        import time

        started = time.perf_counter()
        result = await self.complete(
            [{"role": "user", "content": "Reply with the single word: pong"}], max_tokens=8, temperature=0
        )
        return {
            "ok": True,
            "provider": result.provider,
            "model": result.model,
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "reply": result.text.strip()[:40],
            "usage": result.usage.__dict__,
            "request_id": result.request_id,
        }
