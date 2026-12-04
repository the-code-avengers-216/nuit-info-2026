"""LLM provider layer: factory selection, Groq base-URL handling, retries on 429, error mapping, structured output.
No network: the SDK client is replaced by a fake that raises the real SDK exception classes."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import groq
import httpx
import pytest
from pydantic import BaseModel, SecretStr

from app.core.config import Settings
from app.llm.base import LLMError
from app.llm.factory import build_provider
from app.llm.providers import GroqProvider, MockProvider, groq_sdk_base_url

REQ = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def reply(content: str, prompt: int = 7, completion: int = 3):
    return SimpleNamespace(
        id="chatcmpl-1", x_groq={"id": "req_123"},
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion),
    )


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def fake_client(*outcomes):
    completions = FakeCompletions(outcomes)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions)), completions


def settings(**kw) -> Settings:
    base = dict(_env_file=None, llm_provider="auto", groq_api_key=None, groq_model=None, llm_max_retries=2,
                llm_timeout_s=5)
    base.update(kw)
    return Settings(**base)


def groq_provider(client, **kw) -> GroqProvider:
    return GroqProvider.from_settings(settings(groq_api_key=SecretStr("gsk_test"), groq_model="test-model", **kw),
                                      client=client)


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- factory
def test_factory_without_key_is_mock():
    provider = build_provider(settings())
    assert isinstance(provider, MockProvider) and provider.is_mock


def test_factory_groq_requested_without_key_falls_back_to_mock():
    assert isinstance(build_provider(settings(llm_provider="groq")), MockProvider)


def test_factory_with_key_selects_groq():
    provider = build_provider(settings(groq_api_key=SecretStr("gsk_x"), groq_model="m"))
    assert provider.name == "groq" and not provider.is_mock
    # The key never appears in the public status.
    assert "gsk_x" not in str(provider.status().__dict__)


def test_mock_provider_never_pretends_to_answer():
    with pytest.raises(LLMError) as err:
        run(MockProvider().complete([{"role": "user", "content": "hi"}]))
    assert err.value.code == "not_configured"


# ---------------------------------------------------------------- base URL
@pytest.mark.parametrize("value,expected", [
    (None, "https://api.groq.com"),
    ("", "https://api.groq.com"),
    ("https://api.groq.com", "https://api.groq.com"),
    ("https://api.groq.com/openai/v1", "https://api.groq.com"),
    ("https://api.groq.com/openai/v1/", "https://api.groq.com"),
    ("https://proxy.example.org", "https://proxy.example.org"),
])
def test_groq_base_url_normalisation(value, expected):
    assert groq_sdk_base_url(value) == expected


def test_groq_sdk_client_targets_single_openai_v1_prefix():
    provider = GroqProvider.from_settings(settings(groq_api_key=SecretStr("gsk_t"), groq_model="m",
                                                   groq_base_url="https://api.groq.com/openai/v1"))
    assert str(provider._client.base_url).rstrip("/") == "https://api.groq.com"
    assert provider.status().base_url == "https://api.groq.com/openai/v1"


# ---------------------------------------------------------------- calls
def test_completion_uses_max_completion_tokens_and_counts_usage():
    client, completions = fake_client(reply("pong"))
    result = run(groq_provider(client).complete([{"role": "user", "content": "ping"}], max_tokens=8))
    assert result.text == "pong" and result.provider == "groq" and result.model == "test-model"
    assert result.usage.prompt_tokens == 7 and result.usage.completion_tokens == 3
    assert result.request_id == "req_123"
    # LLM_MAX_COMPLETION_TOKENS (default 2048) is a floor: reasoning models need room beyond the visible answer.
    assert completions.calls[0]["max_completion_tokens"] == 2048 and "max_tokens" not in completions.calls[0]
    assert "reasoning_effort" not in completions.calls[0]  # only sent when configured


def test_reasoning_effort_and_larger_agent_budget_are_sent():
    client, completions = fake_client(reply("ok"))
    run(groq_provider(client, llm_reasoning_effort="low").complete([{"role": "user", "content": "x"}], max_tokens=8000))
    assert completions.calls[0]["reasoning_effort"] == "low"
    assert completions.calls[0]["max_completion_tokens"] == 8000


def test_rate_limit_is_retried_with_retry_after():
    limited = groq.RateLimitError("rate limited", response=httpx.Response(429, headers={"retry-after": "0"}, request=REQ),
                                  body=None)
    client, completions = fake_client(limited, reply("ok"))
    result = run(groq_provider(client).complete([{"role": "user", "content": "x"}]))
    assert result.text == "ok" and len(completions.calls) == 2


def test_rate_limit_gives_up_after_max_retries():
    def limited():
        return groq.RateLimitError("rate", response=httpx.Response(429, headers={"retry-after": "0"}, request=REQ), body=None)
    client, completions = fake_client(limited(), limited(), limited())
    with pytest.raises(LLMError) as err:
        run(groq_provider(client, llm_max_retries=2).complete([{"role": "user", "content": "x"}]))
    assert err.value.code == "rate_limited" and len(completions.calls) == 3


def test_auth_error_is_not_retried_and_is_explained():
    unauthorized = groq.AuthenticationError("bad key", response=httpx.Response(401, request=REQ), body=None)
    client, completions = fake_client(unauthorized)
    with pytest.raises(LLMError) as err:
        run(groq_provider(client).complete([{"role": "user", "content": "x"}]))
    assert err.value.code == "auth" and err.value.status == 401 and len(completions.calls) == 1
    assert "gsk_" not in err.value.user_message


def test_timeout_is_mapped_and_retried(monkeypatch):
    monkeypatch.setattr("app.llm.chat_provider.random.random", lambda: 0.0)
    monkeypatch.setattr("app.llm.chat_provider.asyncio.sleep", _no_sleep)
    client, completions = fake_client(groq.APITimeoutError(request=REQ), groq.APITimeoutError(request=REQ),
                                      groq.APITimeoutError(request=REQ))
    with pytest.raises(LLMError) as err:
        run(groq_provider(client, llm_max_retries=2).complete([{"role": "user", "content": "x"}]))
    assert err.value.code == "timeout" and len(completions.calls) == 3


def test_model_not_found_is_explained():
    missing = groq.NotFoundError("no such model", response=httpx.Response(404, request=REQ), body=None)
    client, _ = fake_client(missing)
    with pytest.raises(LLMError) as err:
        run(groq_provider(client).complete([{"role": "user", "content": "x"}]))
    assert err.value.code == "not_found"


class Verdict(BaseModel):
    label: str
    score: float


def test_structured_output_with_one_repair():
    client, completions = fake_client(reply("sorry, here it is: {label: nope"), reply('```json\n{"label": "ok", "score": 0.9}\n```'))
    result = run(groq_provider(client).complete([{"role": "system", "content": "s"}, {"role": "user", "content": "x"}],
                                                 schema=Verdict))
    assert result.data == {"label": "ok", "score": 0.9}
    assert completions.calls[0]["response_format"] == {"type": "json_object"}
    assert len(completions.calls) == 2  # one repair attempt
    assert result.usage.total_tokens == 20  # usage of both calls is counted


def test_structured_output_invalid_twice_fails_cleanly():
    client, _ = fake_client(reply("not json"), reply("still not json"))
    with pytest.raises(LLMError) as err:
        run(groq_provider(client).complete([{"role": "user", "content": "x"}], schema=Verdict))
    assert err.value.code == "invalid_output"


def test_missing_model_id_is_reported():
    provider = GroqProvider.from_settings(settings(groq_api_key=SecretStr("gsk_t"), groq_model=None),
                                          client=fake_client()[0])
    assert provider.status().configured is False
    with pytest.raises(LLMError) as err:
        run(provider.complete([{"role": "user", "content": "x"}]))
    assert err.value.code == "not_configured"


async def _no_sleep(_delay):
    return None
