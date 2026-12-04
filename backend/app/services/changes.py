"""Human-in-the-loop change management.

Agents never modify a document directly. They propose span-anchored changes (a ChangeSet) on a specific version;
the user accepts / rejects / edits each change; `apply_changeset` then creates a NEW version. Version 1 (the
original) is never modified, so it is always recoverable.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.database.models import Change, ChangeSet, Document, DocumentVersion, iso, utcnow

VALID_KINDS = {"grammar", "style", "factual", "structure", "generated", "missing_info"}


@dataclass
class ProposedChange:
    kind: str
    start: int
    end: int
    original_text: str
    suggested_text: str
    explanation: str = ""
    sources: list[dict[str, Any]] = field(default_factory=list)
    verification_status: str | None = None


class ChangeConflict(ValueError):
    pass


def word_diff(a: str, b: str) -> list[dict[str, str]]:
    """Word-level diff ops for display: [{op: equal|insert|delete, text}]."""
    ta, tb = re.findall(r"\s+|[^\s]+", a), re.findall(r"\s+|[^\s]+", b)
    ops: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=ta, b=tb, autojunk=False).get_opcodes():
        if tag == "equal":
            ops.append({"op": "equal", "text": "".join(ta[i1:i2])})
        else:
            if i2 > i1:
                ops.append({"op": "delete", "text": "".join(ta[i1:i2])})
            if j2 > j1:
                ops.append({"op": "insert", "text": "".join(tb[j1:j2])})
    return ops


def current_version(db: Session, document: Document) -> DocumentVersion:
    version = db.get(DocumentVersion, document.current_version_id) if document.current_version_id else None
    if version is None:
        version = document.versions[-1]
    return version


def add_version(db: Session, document: Document, content: str, source: str, note: str = "") -> DocumentVersion:
    number = (max((v.version_no for v in document.versions), default=0)) + 1
    version = DocumentVersion(document_id=document.id, version_no=number, content=content, source=source, note=note)
    db.add(version)
    db.flush()
    document.current_version_id = version.id
    document.updated_at = utcnow()
    document.versions.append(version)
    return version


def create_changeset(
    db: Session,
    *,
    document: Document,
    base: DocumentVersion,
    agent: str,
    title: str,
    mode: str,
    changes: list[ProposedChange],
    run_id: str | None = None,
) -> ChangeSet | None:
    """Validate and store proposals. Overlapping or mis-anchored proposals are dropped, never 'fixed'."""
    content = base.content
    accepted: list[ProposedChange] = []
    for ch in sorted(changes, key=lambda c: (c.start, c.end)):
        if ch.kind not in VALID_KINDS:
            continue
        if not (0 <= ch.start <= ch.end <= len(content)) or content[ch.start : ch.end] != ch.original_text:
            continue  # anchor does not match the base text: discard (anti-hallucination)
        if ch.original_text == ch.suggested_text:
            continue
        if accepted and ch.start < accepted[-1].end and ch.end > ch.start:
            continue  # overlapping edit
        accepted.append(ch)
    if not accepted:
        return None
    cs = ChangeSet(document_id=document.id, base_version_id=base.id, agent=agent, title=title, mode=mode, run_id=run_id)
    db.add(cs)
    db.flush()
    for i, ch in enumerate(accepted):
        db.add(Change(
            changeset_id=cs.id, position=i, kind=ch.kind, start=ch.start, end=ch.end,
            original_text=ch.original_text, suggested_text=ch.suggested_text, explanation=ch.explanation,
            sources=ch.sources, verification_status=ch.verification_status,
        ))
    db.flush()
    db.refresh(cs)
    return cs


def set_change_status(change: Change, status: str, final_text: str | None = None) -> Change:
    if status not in ("pending", "accepted", "rejected", "edited"):
        raise ValueError("invalid status")
    if change.changeset.status != "open":
        raise ChangeConflict("This change set has already been applied or discarded.")
    if status == "edited":
        if final_text is None:
            raise ValueError("final_text is required for an edited change")
        change.final_text = final_text
    elif status != "edited":
        change.final_text = None
    change.status = status
    return change


def apply_changeset(db: Session, changeset: ChangeSet) -> DocumentVersion:
    """Create a new version from the base version + accepted/edited changes."""
    if changeset.status != "open":
        raise ChangeConflict("This change set has already been applied or discarded.")
    if any(c.status == "pending" for c in changeset.changes):
        raise ChangeConflict("Some changes are still pending: accept or reject each one first.")
    document = db.get(Document, changeset.document_id)
    base = db.get(DocumentVersion, changeset.base_version_id)
    if document is None or base is None:
        raise ChangeConflict("The document or its base version no longer exists.")
    current = current_version(db, document)
    if current.id != base.id and current.content != base.content:
        raise ChangeConflict(
            "The document changed since these suggestions were made. Re-run the analysis on the latest version."
        )
    content = base.content
    pieces: list[str] = []
    cursor = 0
    for ch in sorted(changeset.changes, key=lambda c: (c.start, c.position)):
        if ch.status not in ("accepted", "edited"):
            continue
        if content[ch.start : ch.end] != ch.original_text:
            raise ChangeConflict(f"Change {ch.id} no longer matches the text.")
        if ch.start < cursor:
            continue
        pieces.append(content[cursor : ch.start])
        pieces.append(ch.final_text if ch.status == "edited" and ch.final_text is not None else ch.suggested_text)
        cursor = ch.end
    pieces.append(content[cursor:])
    accepted = sum(1 for c in changeset.changes if c.status in ("accepted", "edited"))
    rejected = sum(1 for c in changeset.changes if c.status == "rejected")
    version = add_version(db, document, "".join(pieces), "review_applied",
                          f"{changeset.title}: {accepted} accepted, {rejected} rejected")
    changeset.status = "applied"
    changeset.applied_version_id = version.id
    return version


def serialize_change(ch: Change, base_content: str | None = None) -> dict[str, Any]:
    final = ch.final_text if ch.status == "edited" and ch.final_text is not None else ch.suggested_text
    data = {
        "id": ch.id, "position": ch.position, "kind": ch.kind, "start": ch.start, "end": ch.end,
        "original_text": ch.original_text, "suggested_text": ch.suggested_text, "final_text": ch.final_text,
        "explanation": ch.explanation, "sources": ch.sources, "verification_status": ch.verification_status,
        "status": ch.status, "diff": word_diff(ch.original_text, final),
    }
    if base_content is not None:
        line_start = base_content.rfind("\n", 0, ch.start) + 1
        line_end = base_content.find("\n", ch.end)
        line_end = len(base_content) if line_end < 0 else line_end
        data["context_before"] = base_content[max(line_start, ch.start - 120) : ch.start]
        data["context_after"] = base_content[ch.end : min(line_end, ch.end + 120)]
    return data


def serialize_changeset(cs: ChangeSet, base_content: str | None = None) -> dict[str, Any]:
    counts = {s: 0 for s in ("pending", "accepted", "rejected", "edited")}
    for c in cs.changes:
        counts[c.status] = counts.get(c.status, 0) + 1
    return {
        "id": cs.id, "document_id": cs.document_id, "base_version_id": cs.base_version_id, "agent": cs.agent,
        "title": cs.title, "mode": cs.mode, "status": cs.status, "applied_version_id": cs.applied_version_id,
        "run_id": cs.run_id, "created_at": iso(cs.created_at), "counts": counts, "total": len(cs.changes),
        "changes": [serialize_change(c, base_content) for c in cs.changes],
    }
