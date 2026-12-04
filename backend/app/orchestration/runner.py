"""Executes an agent workflow: persists every step and publishes real-time status events."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from app.agents.base import Agent, AgentOutput, DocSnapshot, RunContext
from app.agents.consistency import ConsistencyAgent
from app.agents.document_analysis import DocumentAnalysisAgent
from app.agents.final_review import FinalReviewAgent
from app.agents.knowledge import KnowledgeAgent
from app.agents.orchestrator import OrchestratorAgent
from app.agents.report import ReportAgent
from app.agents.writing import WritingAgent
from app.core.config import get_settings
from app.core.text import detect_language
from app.database.db import session_scope
from app.database.models import AgentRun, AgentStep, Conversation, Document, Message, iso, utcnow
from app.knowledge.store import get_kb
from app.llm.factory import get_provider
from app.services.changes import current_version
from app.services.rag import get_index

from .events import broker
from .intents import plan_for

log = logging.getLogger(__name__)

AGENTS: dict[str, Agent] = {a.key: a for a in (
    OrchestratorAgent(), DocumentAnalysisAgent(), WritingAgent(), ConsistencyAgent(), KnowledgeAgent(), ReportAgent(),
    FinalReviewAgent(),
)}
TASK_LABELS = {
    ("orchestrator", "classify"): "Understand the request", ("orchestrator", "plan"): "Plan the report workflow",
    ("orchestrator", "synthesize"): "Assemble the answer", ("analysis", "analyze"): "Analyse documents",
    ("knowledge", "retrieve"): "Retrieve knowledge", ("consistency", "verify"): "Verify consistency",
    ("consistency", "compare"): "Cross-check documents", ("consistency", "missing"): "Find missing information",
    ("writing", "correct"): "Propose corrections", ("writing", "rewrite"): "Rewrite content",
    ("report", "generate"): "Write the report", ("final_review", "review"): "Final quality review",
}


def agent_catalog() -> list[dict[str, str]]:
    return [{"key": a.key, "name": a.name, "role": a.role} for a in AGENTS.values()]


def create_run(*, request: str, document_ids: list[str], conversation_id: str | None, kind: str = "chat",
               language: str | None = None) -> str:
    provider = get_provider()
    with session_scope() as db:
        run = AgentRun(conversation_id=conversation_id, kind=kind, request=request, document_ids=document_ids,
                       language=language or detect_language(request), provider=provider.name, model=provider.model,
                       is_mock=provider.is_mock, status="processing")
        db.add(run)
        db.flush()
        run_id = run.id
    broker.open(run_id)
    return run_id


async def _load_documents(document_ids: list[str], timeout_s: float = 90) -> tuple[list[DocSnapshot], list[str]]:
    """Wait for uploads still being processed, then snapshot the current version of each document."""
    deadline = time.monotonic() + timeout_s
    while True:
        with session_scope() as db:
            docs = [db.get(Document, i) for i in document_ids]
            pending = [d for d in docs if d is not None and d.status == "processing"]
            if not pending or time.monotonic() > deadline:
                snapshots, problems = [], []
                for i, d in zip(document_ids, docs):
                    if d is None:
                        problems.append(f"Document {i} not found (it may have expired).")
                    elif d.status != "ready" or not d.versions:
                        problems.append(f"'{d.filename}' is not usable: {d.error or d.status}.")
                    else:
                        v = current_version(db, d)
                        snapshots.append(DocSnapshot(id=d.id, name=d.filename, title=d.title, content=v.content,
                                                     version_id=v.id, structure=d.structure or [], entities=d.entities or {},
                                                     injection_flags=d.injection_flags or [], language=d.language))
                return snapshots, problems
        await asyncio.sleep(0.4)


async def execute_run(run_id: str, *, report_spec: dict[str, Any] | None = None) -> None:
    started = time.perf_counter()
    with session_scope() as db:
        run = db.get(AgentRun, run_id)
        request, document_ids, language = run.request, list(run.document_ids or []), run.language
        conversation_id, kind = run.conversation_id, run.kind
    provider = get_provider()
    await broker.publish(run_id, {"type": "run_started", "run_id": run_id, "request": request, "provider": provider.name,
                                  "model": provider.model, "is_mock": provider.is_mock, "kind": kind})
    tokens = {"prompt": 0, "completion": 0}
    try:
        documents, doc_problems = await _load_documents(document_ids)
        if report_spec and report_spec.get("language"):
            language = report_spec["language"]
        ctx = RunContext(run_id=run_id, request=request, language=language, documents=documents, llm=provider,
                         kb=get_kb(), index=get_index(), max_context_chars=get_settings().llm_max_context_chars)
        if report_spec:
            ctx.params["spec"] = report_spec
            ctx.params["subject"] = report_spec.get("subject")
            ctx.params["length"] = report_spec.get("length", "medium")

        # Step 0 — orchestrator decides the workflow.
        first = ("orchestrator", "plan") if kind == "report" else ("orchestrator", "classify")
        steps = await _persist_plan(run_id, [first])
        out0 = await _run_step(ctx, steps[0], tokens, extra_warnings=doc_problems)
        intent = "generate_report" if kind == "report" else (out0.data.get("intent") if out0 else "qa")
        ctx.intent = intent
        with session_scope() as db:
            db.get(AgentRun, run_id).intent = intent

        rest = await _persist_plan(run_id, plan_for(intent, len(documents), request), offset=1)
        await broker.publish(run_id, {"type": "plan", "intent": intent, "steps": [_step_dict(s) for s in steps + rest]})
        for step in rest:
            await _run_step(ctx, step, tokens)

        synth = ctx.results.get("orchestrator.synthesize", {})
        blocks = synth.get("blocks", [])
        step_warnings = _collect_warnings(run_id)
        if step_warnings:
            blocks.append({"type": "warnings", "provenance": "system", "items": step_warnings})
        needs_review = any(b["type"] in ("changesets", "report") for b in blocks)
        status = "needs_review" if needs_review else "completed"
        message_id = None
        with session_scope() as db:
            run = db.get(AgentRun, run_id)
            run.status = status
            run.finished_at = utcnow()
            run.prompt_tokens, run.completion_tokens = tokens["prompt"], tokens["completion"]
            run.result = {"intent": intent, "duration_ms": round((time.perf_counter() - started) * 1000)}
            if conversation_id:
                text = next((b["text"] for b in blocks if b["type"] == "text"), "")
                msg = Message(conversation_id=conversation_id, role="assistant", content=text, blocks=blocks,
                              run_id=run_id, is_mock=provider.is_mock, document_ids=document_ids)
                db.add(msg)
                conv = db.get(Conversation, conversation_id)
                if conv:
                    conv.updated_at = utcnow()
                db.flush()
                message_id = msg.id
        await broker.publish(run_id, {"type": "final", "status": status, "message_id": message_id, "intent": intent,
                                      "tokens": tokens, "blocks": blocks,
                                      "duration_ms": round((time.perf_counter() - started) * 1000)}, final=True)
    except Exception as exc:  # noqa: BLE001 - a run must always terminate visibly
        log.exception("Run %s failed", run_id)
        with session_scope() as db:
            run = db.get(AgentRun, run_id)
            run.status = "failed"
            run.error = f"{type(exc).__name__}: {exc}"[:500]
            run.finished_at = utcnow()
            if conversation_id:
                db.add(Message(conversation_id=conversation_id, role="assistant", run_id=run_id, is_mock=provider.is_mock,
                               content="", blocks=[{"type": "error", "provenance": "system",
                                                    "text": f"The workflow failed: {type(exc).__name__}. See the agent monitor."}]))
        await broker.publish(run_id, {"type": "final", "status": "failed", "error": str(exc)[:300]}, final=True)


async def _persist_plan(run_id: str, plan: list[tuple[str, str]], offset: int = 0) -> list[AgentStep]:
    with session_scope() as db:
        steps = []
        for i, (agent, task) in enumerate(plan):
            step = AgentStep(run_id=run_id, position=offset + i, agent=agent, task=task, status="waiting")
            db.add(step)
            steps.append(step)
        run = db.get(AgentRun, run_id)
        run.plan = (run.plan or []) + [{"agent": a, "task": t} for a, t in plan]
        db.flush()
        return steps


def _step_dict(step: AgentStep) -> dict[str, Any]:
    agent = AGENTS.get(step.agent)
    return {"id": step.id, "position": step.position, "agent": step.agent, "agent_name": agent.name if agent else step.agent,
            "task": step.task, "label": TASK_LABELS.get((step.agent, step.task), step.task), "status": step.status,
            "mode": step.mode, "summary": step.summary, "warnings": step.warnings or [], "error": step.error,
            "prompt_tokens": step.prompt_tokens, "completion_tokens": step.completion_tokens,
            "started_at": iso(step.started_at),
            "finished_at": iso(step.finished_at)}


async def _run_step(ctx: RunContext, step: AgentStep, tokens: dict[str, int],
                    extra_warnings: list[str] | None = None) -> AgentOutput | None:
    agent = AGENTS[step.agent]
    with session_scope() as db:
        s = db.get(AgentStep, step.id)
        s.status, s.started_at = "processing", utcnow()
    await broker.publish(ctx.run_id, {"type": "step_started", "step_id": step.id, "agent": step.agent, "task": step.task})
    t0 = time.perf_counter()
    try:
        out = await agent.run(ctx, step.task)
        ctx.results[f"{step.agent}.{step.task}"] = out.data
        status = "needs_review" if out.needs_review else "completed"
        warnings = (extra_warnings or []) + out.warnings
        tokens["prompt"] += out.usage.prompt_tokens
        tokens["completion"] += out.usage.completion_tokens
        with session_scope() as db:
            s = db.get(AgentStep, step.id)
            s.status, s.mode, s.summary, s.warnings = status, out.mode, out.summary, warnings
            s.output = _output_digest(out.data)
            s.prompt_tokens, s.completion_tokens = out.usage.prompt_tokens, out.usage.completion_tokens
            s.finished_at = utcnow()
            payload = _step_dict(s)
        await broker.publish(ctx.run_id, {"type": "step_completed", "duration_ms": round((time.perf_counter() - t0) * 1000),
                                          "step": payload})
        return out
    except Exception as exc:  # noqa: BLE001 - one failing agent must not hide the others' work
        log.exception("Agent %s.%s failed", step.agent, step.task)
        with session_scope() as db:
            s = db.get(AgentStep, step.id)
            s.status, s.error, s.finished_at = "failed", f"{type(exc).__name__}: {exc}"[:400], utcnow()
            payload = _step_dict(s)
        await broker.publish(ctx.run_id, {"type": "step_failed", "duration_ms": round((time.perf_counter() - t0) * 1000),
                                          "step": payload})
        return None


def _output_digest(data: dict[str, Any]) -> dict[str, Any]:
    """Keep a small, content-light trace of each step (counts and ids, not document text)."""
    digest: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, list):
            digest[key] = {"count": len(value)}
            if value and isinstance(value[0], dict) and "id" in value[0]:
                digest[key]["ids"] = [v.get("id") for v in value[:20]]
        elif isinstance(value, (str, int, float, bool)) or value is None:
            digest[key] = value if not isinstance(value, str) or len(value) < 200 else value[:200] + "…"
    return digest


def _collect_warnings(run_id: str) -> list[str]:
    with session_scope() as db:
        run = db.get(AgentRun, run_id)
        seen: list[str] = []
        for s in run.steps:
            for w in s.warnings or []:
                if w not in seen:
                    seen.append(w)
            if s.status == "failed":
                seen.append(f"{AGENTS[s.agent].name} failed: {s.error}")
        return seen


def serialize_run(run: AgentRun) -> dict[str, Any]:
    return {
        "id": run.id, "conversation_id": run.conversation_id, "kind": run.kind, "request": run.request[:300],
        "intent": run.intent, "language": run.language, "status": run.status, "document_ids": run.document_ids,
        "provider": run.provider, "model": run.model, "is_mock": run.is_mock, "prompt_tokens": run.prompt_tokens,
        "completion_tokens": run.completion_tokens, "error": run.error, "result": run.result,
        "started_at": iso(run.started_at),
        "finished_at": iso(run.finished_at),
        "steps": [_step_dict(s) for s in run.steps],
    }
