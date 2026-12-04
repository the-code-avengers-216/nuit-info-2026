"""Health, LLM provider status/test/models, privacy settings, dashboard statistics, agent catalogue."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.db import get_db
from app.database.models import AgentRun, Change, ChangeSet, Conversation, Document, Report
from app.knowledge.store import get_kb
from app.llm.base import LLMError
from app.llm.factory import get_provider
from app.orchestration.runner import agent_catalog, serialize_run
from app.services.documents import serialize_document
from app.services.rag import get_index

router = APIRouter(prefix="/api", tags=["system"])


def _llm_status() -> dict:
    status = get_provider().status()
    return {"provider": status.provider, "model": status.model, "is_mock": status.is_mock,
            "configured": status.configured, "base_url": status.base_url, "notes": status.notes}


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    index = get_index()
    return {
        "status": "ok", "app": settings.app_name, "version": settings.app_version, "llm": _llm_status(),
        "retrieval": {"mode": index.mode, "embeddings": index.embedding_state, "error": index.embedding_error,
                      "kb_indexed": index.count("kb")},
        "knowledge_base": {"records": len(get_kb().events), "rejected": len(get_kb().report.rejected)},
    }


@router.get("/llm/status")
def llm_status() -> dict:
    return _llm_status()


@router.post("/llm/test")
async def llm_test() -> dict:
    provider = get_provider()
    if provider.is_mock:
        return {"ok": False, "provider": "mock", "error": "Demo mode: no provider configured, nothing to test.",
                "code": "not_configured"}
    try:
        return await provider.test_connection()
    except LLMError as exc:
        return {"ok": False, "provider": provider.name, "model": provider.model, "error": exc.user_message, "code": exc.code}


@router.get("/llm/models")
async def llm_models() -> dict:
    provider = get_provider()
    if provider.is_mock:
        return {"provider": "mock", "models": [], "configured_model": None}
    try:
        models = await provider.list_models()
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=exc.user_message) from exc
    configured = provider.model
    return {"provider": provider.name, "configured_model": configured,
            "configured_model_available": any(m.id == configured for m in models),
            "models": [m.__dict__ for m in models]}


@router.get("/settings/privacy")
def privacy() -> dict:
    s = get_settings()
    provider = get_provider()
    return {
        "document_retention_hours": s.document_retention_hours,
        "original_files_stored": False,
        "vector_store": "in-memory (not persisted)",
        "max_upload_mb": s.max_upload_mb,
        "provider": provider.name,
        "provider_zero_data_retention": s.provider_zero_data_retention,
        "data_leaves_server": not provider.is_mock,
        "checklist": [
            "Sign the provider's Data Processing Agreement (DPA) and review its sub-processors.",
            "Enable Zero Data Retention in the provider console if available (Groq: Data Controls).",
            "Check where data is processed/stored (Groq documents US storage with SCCs) and record the transfer basis.",
            "Inform users that they interact with AI and label AI-generated content (EU AI Act transparency).",
            "Keep DOCUMENT_RETENTION_HOURS as short as the use case allows.",
        ],
    }


@router.get("/agents")
def agents() -> list[dict]:
    return agent_catalog()


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db, scope="function")) -> dict:
    runs = db.scalars(select(AgentRun).order_by(AgentRun.started_at.desc()).limit(8)).all()
    docs = db.scalars(select(Document).order_by(Document.updated_at.desc()).limit(6)).all()
    convs = db.scalars(select(Conversation).order_by(Conversation.updated_at.desc()).limit(6)).all()
    agent_counts = {}
    for run in db.scalars(select(AgentRun).order_by(AgentRun.started_at.desc()).limit(200)).all():
        for s in run.steps:
            agent_counts.setdefault(s.agent, {"completed": 0, "needs_review": 0, "failed": 0})
            if s.status in agent_counts[s.agent]:
                agent_counts[s.agent][s.status] += 1
    tokens = db.execute(select(func.coalesce(func.sum(AgentRun.prompt_tokens), 0),
                               func.coalesce(func.sum(AgentRun.completion_tokens), 0))).one()
    return {
        "stats": {
            "documents": db.scalar(select(func.count(Document.id))),
            "conversations": db.scalar(select(func.count(Conversation.id))),
            "runs": db.scalar(select(func.count(AgentRun.id))),
            "reports": db.scalar(select(func.count(Report.id))),
            "changes_proposed": db.scalar(select(func.count(Change.id))),
            "changes_accepted": db.scalar(select(func.count(Change.id)).where(Change.status.in_(["accepted", "edited"]))),
            "changes_rejected": db.scalar(select(func.count(Change.id)).where(Change.status == "rejected")),
            "changesets_open": db.scalar(select(func.count(ChangeSet.id)).where(ChangeSet.status == "open")),
            "prompt_tokens": tokens[0], "completion_tokens": tokens[1],
            "kb_records": len(get_kb().events),
        },
        "recent_runs": [serialize_run(r) for r in runs],
        "recent_documents": [serialize_document(db, d) for d in docs],
        "recent_conversations": [{"id": c.id, "title": c.title, "updated_at": c.updated_at.isoformat()} for c in convs],
        "agent_activity": agent_counts,
        "agents": agent_catalog(),
    }
