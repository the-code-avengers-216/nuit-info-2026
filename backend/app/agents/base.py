"""Agent base class and the context shared along one run.

Each agent has a single responsibility, its own instructions and its own output schema. When a real LLM is
configured, agents call it through the provider interface; otherwise (or if the call fails) they use their
deterministic/heuristic implementation and say so via `mode`, which the UI displays on every result.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from app.knowledge.store import KnowledgeBase
from app.llm.base import LLMError, LLMProvider, TokenUsage
from app.llm.prompts import system_prompt, wrap_document
from app.services.rag import HybridIndex

log = logging.getLogger(__name__)


@dataclass
class DocSnapshot:
    id: str
    name: str
    title: str
    content: str
    version_id: str
    structure: list[dict[str, Any]]
    entities: dict[str, Any]
    injection_flags: list[dict[str, Any]]
    language: str


@dataclass
class RunContext:
    run_id: str
    request: str
    language: str
    documents: list[DocSnapshot]
    llm: LLMProvider
    kb: KnowledgeBase
    index: HybridIndex
    intent: str = "qa"
    params: dict[str, Any] = field(default_factory=dict)
    results: dict[str, Any] = field(default_factory=dict)  # "agent.task" -> AgentOutput.data
    max_context_chars: int = 24000

    @property
    def use_llm(self) -> bool:
        return not self.llm.is_mock

    def doc(self, doc_id: str) -> DocSnapshot | None:
        return next((d for d in self.documents if d.id == doc_id), None)


@dataclass
class AgentOutput:
    summary: str
    data: dict[str, Any] = field(default_factory=dict)
    mode: str = "deterministic"  # llm | heuristic | deterministic | heuristic_fallback | llm+deterministic
    needs_review: bool = False
    warnings: list[str] = field(default_factory=list)
    usage: TokenUsage = field(default_factory=TokenUsage)


class Agent:
    key: str = "agent"
    name: str = "Agent"
    role: str = ""

    async def run(self, ctx: RunContext, task: str) -> AgentOutput:  # pragma: no cover - abstract
        raise NotImplementedError

    # ------------------------------------------------------------------ helpers
    async def ask_llm(
        self,
        ctx: RunContext,
        *,
        instructions: str,
        content: str,
        schema: type[BaseModel],
        usage: TokenUsage,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        """Structured call. Raises LLMError (callers decide whether to fall back)."""
        result = await ctx.llm.complete(
            [
                {"role": "system", "content": system_prompt(instructions, ctx.language)},
                {"role": "user", "content": content},
            ],
            schema=schema,
            max_tokens=max_tokens,
        )
        usage.add(result.usage)
        assert result.data is not None
        return result.data

    @staticmethod
    def doc_block(ctx: RunContext, doc: DocSnapshot, max_chars: int | None = None) -> str:
        return wrap_document(doc.id, doc.name, doc.content, max_chars or ctx.max_context_chars)

    @staticmethod
    def fallback_warning(exc: LLMError) -> str:
        return f"LLM unavailable ({exc.code}): {exc.user_message} A deterministic fallback was used."
