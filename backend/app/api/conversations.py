"""Conversations, messages (start agent runs), prompt correction check, run inspection and live events."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.writing import check_prompt
from app.database.db import get_db
from app.database.models import AgentRun, Conversation, Message, iso, utcnow
from app.llm.factory import get_provider
from app.orchestration.events import broker
from app.orchestration.runner import create_run, execute_run, serialize_run

router = APIRouter(prefix="/api", tags=["conversations"])
_tasks: set[asyncio.Task] = set()


def spawn(coro) -> None:  # noqa: ANN001
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


class ConversationIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    original_text: str | None = Field(default=None, max_length=8000)
    prompt_decision: str | None = Field(default=None, pattern="^(accepted|rejected|edited|none)$")
    document_ids: list[str] = Field(default_factory=list, max_length=5)


class PromptCheckIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    language: str | None = Field(default=None, pattern="^(fr|en)$")


def _message_dict(m: Message) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "original_text": m.original_text,
            "prompt_decision": m.prompt_decision, "blocks": m.blocks or [], "document_ids": m.document_ids or [],
            "run_id": m.run_id, "is_mock": m.is_mock, "created_at": iso(m.created_at)}


def _conv_dict(c: Conversation, with_messages: bool = False) -> dict:
    data = {"id": c.id, "title": c.title, "created_at": iso(c.created_at), "updated_at": iso(c.updated_at)}
    if with_messages:
        data["messages"] = [_message_dict(m) for m in c.messages]
    return data


@router.get("/conversations")
def list_conversations(db: Session = Depends(get_db, scope="function")) -> list[dict]:
    return [_conv_dict(c) for c in db.scalars(select(Conversation).order_by(Conversation.updated_at.desc()).limit(100))]


@router.post("/conversations")
def create_conversation(body: ConversationIn, db: Session = Depends(get_db, scope="function")) -> dict:
    conv = Conversation(title=body.title or "Nouvelle conversation")
    db.add(conv)
    db.flush()
    return _conv_dict(conv, True)


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    conv = db.get(Conversation, conv_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return _conv_dict(conv, True)


@router.patch("/conversations/{conv_id}")
def rename_conversation(conv_id: str, body: ConversationIn, db: Session = Depends(get_db, scope="function")) -> dict:
    conv = db.get(Conversation, conv_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    if body.title:
        conv.title = body.title
    return _conv_dict(conv)


@router.delete("/conversations/{conv_id}")
def delete_conversation(conv_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    conv = db.get(Conversation, conv_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    db.delete(conv)
    return {"deleted": conv_id}


@router.post("/conversations/{conv_id}/messages")
async def post_message(conv_id: str, body: MessageIn, db: Session = Depends(get_db, scope="function")) -> dict:
    conv = db.get(Conversation, conv_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    text = body.text.strip()
    run_id = create_run(request=text, document_ids=body.document_ids, conversation_id=conv_id)
    msg = Message(conversation_id=conv_id, role="user", content=text, run_id=run_id, document_ids=body.document_ids,
                  original_text=body.original_text if body.original_text and body.original_text != text else None,
                  prompt_decision=body.prompt_decision, is_mock=get_provider().is_mock)
    db.add(msg)
    if not conv.messages or conv.title in ("Nouvelle conversation", "New conversation"):
        conv.title = text[:80] + ("…" if len(text) > 80 else "")
    conv.updated_at = utcnow()
    db.flush()
    db.commit()
    spawn(execute_run(run_id))
    return {"message": _message_dict(msg), "run_id": run_id}


@router.post("/prompt/check")
async def prompt_check(body: PromptCheckIn) -> dict:
    """Writing agent, prompt mode: returns original + suggestion. The client decides; nothing is replaced here."""
    return await check_prompt(body.text, get_provider(), body.language)


@router.get("/runs")
def list_runs(limit: int = 30, db: Session = Depends(get_db, scope="function")) -> list[dict]:
    runs = db.scalars(select(AgentRun).order_by(AgentRun.started_at.desc()).limit(min(limit, 100))).all()
    return [serialize_run(r) for r in runs]


@router.get("/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    run = db.get(AgentRun, run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    return serialize_run(run)


@router.get("/runs/{run_id}/events")
async def run_events(run_id: str, db: Session = Depends(get_db, scope="function")) -> StreamingResponse:
    if not broker.has(run_id):
        run = db.get(AgentRun, run_id)
        if not run:
            raise HTTPException(404, "Run not found")
        snapshot = serialize_run(run)

        async def replay():
            import json

            yield f"event: snapshot\ndata: {json.dumps({'type': 'snapshot', 'run': snapshot}, default=str)}\n\n"

        return StreamingResponse(replay(), media_type="text/event-stream")
    return StreamingResponse(broker.stream(run_id), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
