"""Shared implementation for providers exposing an OpenAI-style Chat Completions API
(Groq's official SDK and the OpenAI SDK share this interface).

Retries, timeouts, structured output and error mapping live here so every provider behaves the same.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from typing import Any

from pydantic import BaseModel, ValidationError

from .base import LLMError, LLMProvider, LLMResult, Message, ModelInfo, ProviderStatus, TokenUsage

log = logging.getLogger(__name__)

_RETRYABLE_STATUS = {408, 409, 429, 498, 500, 502, 503, 504}


def map_exception(exc: Exception) -> LLMError:
    """Translate SDK exceptions (groq / openai share class names) into LLMError."""
    name = type(exc).__name__
    status = getattr(exc, "status_code", None)
    if name in ("APITimeoutError", "TimeoutException", "ReadTimeout") or isinstance(exc, asyncio.TimeoutError):
        return LLMError("timeout", "The model provider did not answer in time.", retryable=True)
    if name in ("APIConnectionError", "ConnectError"):
        return LLMError("unavailable", "Could not reach the model provider (network or base URL).", retryable=True)
    if status == 401:
        return LLMError("auth", "The API key was rejected (401). Check the key in your .env file.", status=401)
    if status == 403:
        return LLMError("forbidden", "Access denied by the provider (403): check permissions or region.", status=403)
    if status == 404:
        return LLMError("not_found", "Model or endpoint not found (404). Check the model id and base URL.", status=404)
    if status == 413:
        return LLMError("too_large", "The request was too large for the provider (413).", status=413)
    if status == 429:
        return LLMError("rate_limited", "Rate limit reached at the provider (429).", retryable=True, status=429)
    if status == 400 or status == 422:
        detail = _error_detail(exc)
        return LLMError("bad_request", f"The provider rejected the request ({status}): {detail}", status=status)
    if status and status >= 500 or status in _RETRYABLE_STATUS:
        return LLMError("provider_error", f"The provider returned an error ({status}).", retryable=True, status=status)
    return LLMError("unknown", f"Unexpected provider error: {name}.")


def _error_detail(exc: Exception) -> str:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])[:200]
    return str(exc)[:200]


def _retry_after_seconds(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    value = headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def extract_json(text: str) -> Any:
    """Parse JSON from a model reply, tolerating code fences or leading prose."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
        if start < 0:
            raise
        end = max(text.rfind("}"), text.rfind("]"))
        return json.loads(text[start : end + 1])


class ChatCompletionsProvider(LLMProvider):
    """Base class: subclasses provide `self._client` (async SDK client) and naming."""

    name = "chat"
    max_tokens_param = "max_completion_tokens"

    def __init__(
        self,
        *,
        client: Any,
        model: str | None,
        base_url: str | None,
        structured_output: str,
        timeout_s: float,
        max_retries: int,
        temperature: float,
        max_tokens: int,
        reasoning_effort: str | None = None,
        max_retry_wait_s: float = 10.0,
    ) -> None:
        self._max_retry_wait_s = max_retry_wait_s
        self._client = client
        self._model = model
        self._base_url = base_url
        self._structured_output = structured_output
        self._timeout_s = timeout_s
        self._max_retries = max_retries
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._reasoning_effort = reasoning_effort

    @property
    def model(self) -> str | None:
        return self._model

    def status(self) -> ProviderStatus:
        notes = [] if self._model else ["No model configured: set the *_MODEL variable (see Settings > Models)."]
        return ProviderStatus(
            provider=self.name, model=self._model, is_mock=False, configured=bool(self._model),
            base_url=self._base_url, notes=notes,
        )

    # ------------------------------------------------------------------ calls
    async def _create(self, **kwargs: Any) -> Any:
        """One chat-completions call with our own retry loop (SDK retries are disabled)."""
        attempt = 0
        while True:
            try:
                return await asyncio.wait_for(
                    self._client.chat.completions.create(**kwargs), timeout=self._timeout_s + 5
                )
            except Exception as exc:  # noqa: BLE001 - mapped below
                error = map_exception(exc)
                if not error.retryable or attempt >= self._max_retries:
                    log.warning("LLM call failed (%s, attempt %d): %s", error.code, attempt + 1, error.user_message)
                    raise error from exc
                delay = _retry_after_seconds(exc)
                if delay is None:
                    delay = min(20.0, (2**attempt) + random.random())
                if delay > self._max_retry_wait_s:
                    # e.g. a 429 asking to wait minutes: fail now so the agents fall back instead of hanging the chat
                    log.warning("LLM %s: provider asks to wait %.0fs, not waiting (limit %.0fs)",
                                error.code, delay, self._max_retry_wait_s)
                    error.user_message = (f"{error.user_message} The provider asks to wait about {delay:.0f}s; "
                                          "this answer uses the demo fallback.")
                    raise error from exc
                attempt += 1
                log.info("LLM %s, retrying in %.1fs (attempt %d/%d)", error.code, delay, attempt, self._max_retries)
                await asyncio.sleep(delay)

    async def complete(
        self,
        messages: list[Message],
        *,
        schema: type[BaseModel] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResult:
        if not self._model:
            raise LLMError("not_configured", "No model id configured for the LLM provider.")
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": list(messages),
            "temperature": self._temperature if temperature is None else temperature,
            # The configured value is a floor: agents can ask for more, never for less.
            self.max_tokens_param: max(max_tokens or 0, self._max_tokens),
        }
        if self._reasoning_effort:
            kwargs["reasoning_effort"] = self._reasoning_effort
        if schema is not None:
            kwargs["messages"] = _with_schema_instruction(kwargs["messages"], schema)
            if self._structured_output == "json_schema":
                kwargs["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema(), "strict": False},
                }
            else:
                kwargs["response_format"] = {"type": "json_object"}

        usage = TokenUsage()
        response = await self._create(**kwargs)
        text, request_id = self._read(response, usage)
        data = None
        if schema is not None:
            try:
                data = schema.model_validate(extract_json(text)).model_dump()
            except (ValueError, ValidationError) as first_error:
                # One repair attempt: show the model its own output and the validation error.
                kwargs["messages"] = kwargs["messages"] + [
                    {"role": "assistant", "content": text[:4000]},
                    {"role": "user", "content": f"That reply was not valid for the required JSON schema: "
                                                f"{str(first_error)[:500]}. Reply again with valid JSON only."},
                ]
                response = await self._create(**kwargs)
                text, request_id = self._read(response, usage)
                try:
                    data = schema.model_validate(extract_json(text)).model_dump()
                except (ValueError, ValidationError) as exc:
                    raise LLMError("invalid_output", "The model returned output that did not match the expected format.") from exc
        return LLMResult(text=text, data=data, usage=usage, model=self._model, provider=self.name, request_id=request_id)

    @staticmethod
    def _read(response: Any, usage: TokenUsage) -> tuple[str, str | None]:
        choice = response.choices[0]
        text = choice.message.content or ""
        if getattr(choice, "finish_reason", None) == "length":
            log.warning("LLM output hit the completion-token limit and may be cut off: raise LLM_MAX_COMPLETION_TOKENS "
                        "or lower LLM_REASONING_EFFORT.")
        u = getattr(response, "usage", None)
        if u is not None:
            usage.add(TokenUsage(
                prompt_tokens=getattr(u, "prompt_tokens", 0) or 0,
                completion_tokens=getattr(u, "completion_tokens", 0) or 0,
                total_tokens=getattr(u, "total_tokens", 0) or 0,
            ))
        x_groq = getattr(response, "x_groq", None)
        request_id = (x_groq or {}).get("id") if isinstance(x_groq, dict) else getattr(x_groq, "id", None)
        return text, request_id or getattr(response, "id", None)

    async def list_models(self) -> list[ModelInfo]:
        try:
            page = await asyncio.wait_for(self._client.models.list(), timeout=self._timeout_s)
        except Exception as exc:  # noqa: BLE001
            raise map_exception(exc) from exc
        models = []
        for m in getattr(page, "data", page):
            extra = getattr(m, "model_extra", None) or {}
            models.append(ModelInfo(
                id=m.id,
                active=getattr(m, "active", extra.get("active")),
                context_window=getattr(m, "context_window", extra.get("context_window")),
                owned_by=getattr(m, "owned_by", None),
            ))
        return sorted(models, key=lambda x: x.id)


def _with_schema_instruction(messages: list[Message], schema: type[BaseModel]) -> list[Message]:
    instruction = (
        "Respond with a single JSON object only (no prose, no code fences) that validates against this JSON schema:\n"
        + json.dumps(schema.model_json_schema(), ensure_ascii=False)
    )
    out = list(messages)
    if out and out[0]["role"] == "system":
        out[0] = {"role": "system", "content": out[0]["content"] + "\n\n" + instruction}
    else:
        out.insert(0, {"role": "system", "content": instruction})
    return out
