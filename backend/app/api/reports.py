"""Report generation runs (structured brief) and report listing."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.database.models import Conversation, Document, Message, Report, iso
from app.llm.factory import get_provider
from app.orchestration.runner import create_run, execute_run

from .conversations import spawn

router = APIRouter(prefix="/api/reports", tags=["reports"])


class ReportSpec(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    subject: str = Field(min_length=2, max_length=1000)
    audience: str = Field(default="", max_length=200)
    language: str = Field(default="fr", pattern="^(fr|en)$")
    length: str = Field(default="medium", pattern="^(short|medium|long)$")
    style: str = Field(default="professional", max_length=60)
    sections: list[str] = Field(default_factory=list, max_length=15)
    instructions: str = Field(default="", max_length=2000)


class ReportIn(BaseModel):
    spec: ReportSpec
    document_ids: list[str] = Field(default_factory=list, max_length=5)
    conversation_id: str | None = None


@router.post("")
async def generate(body: ReportIn, db: Session = Depends(get_db, scope="function")) -> dict:
    spec = body.spec.model_dump()
    if not spec["sections"]:
        from app.agents.report import DEFAULT_SECTIONS

        spec["sections"] = DEFAULT_SECTIONS[spec["language"]]
    if not spec["audience"]:
        spec["audience"] = "décideurs" if spec["language"] == "fr" else "decision makers"
    request = (f"Rapport « {spec['title']} » : {spec['subject']}" if spec["language"] == "fr"
               else f"Report '{spec['title']}': {spec['subject']}")
    conv_id = body.conversation_id
    if conv_id is None:
        conv = Conversation(title=spec["title"][:80])
        db.add(conv)
        db.flush()
        conv_id = conv.id
        db.commit()  # release the SQLite write lock before the run is created in its own session
    run_id = create_run(request=request, document_ids=body.document_ids, conversation_id=conv_id, kind="report",
                        language=spec["language"])
    db.add(Message(conversation_id=conv_id, role="user", content=request, run_id=run_id, document_ids=body.document_ids,
                   is_mock=get_provider().is_mock, blocks=[{"type": "report_brief", "spec": spec}]))
    db.commit()
    spawn(execute_run(run_id, report_spec=spec))
    return {"run_id": run_id, "conversation_id": conv_id}


@router.get("")
def list_reports(db: Session = Depends(get_db, scope="function")) -> list[dict]:
    out = []
    for r in db.scalars(select(Report).order_by(Report.created_at.desc()).limit(100)):
        doc = db.get(Document, r.document_id)
        out.append({"id": r.id, "title": r.title, "document_id": r.document_id, "run_id": r.run_id, "spec": r.spec,
                    "review": r.review, "sources": len(r.sources or []), "created_at": iso(r.created_at),
                    "versions": len(doc.versions) if doc else 0})
    return out
