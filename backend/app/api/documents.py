"""Documents (upload, paste, versions, export) and change-set review (accept / reject / edit / apply)."""
from __future__ import annotations

import re
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import UploadRejected, validate_upload
from app.database.db import get_db
from app.database.models import Change, ChangeSet, Document, DocumentVersion
from app.services.changes import (
    ChangeConflict, add_version, apply_changeset, current_version, serialize_changeset, set_change_status, word_diff,
)
from app.services.documents import (
    create_document, finalize_document, process_upload, refresh_after_new_version, serialize_document,
)
from app.services.export import EXPORT_TYPES, export_document
from app.services.rag import get_index

router = APIRouter(prefix="/api", tags=["documents"])


class PasteIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=400_000)


class VersionIn(BaseModel):
    content: str = Field(max_length=800_000)
    note: str = Field(default="", max_length=300)


class ChangeUpdate(BaseModel):
    status: str = Field(pattern="^(pending|accepted|rejected|edited)$")
    final_text: str | None = Field(default=None, max_length=100_000)


class BulkUpdate(BaseModel):
    status: str = Field(pattern="^(pending|accepted|rejected)$")


def _get_doc(db: Session, doc_id: str) -> Document:
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found (it may have expired).")
    return doc


async def _read_limited(file: UploadFile, max_bytes: int) -> bytes:
    chunks, total = [], 0
    while chunk := await file.read(1024 * 256):
        total += len(chunk)
        if total > max_bytes:
            raise UploadRejected(f"The file exceeds the {max_bytes // (1024 * 1024)} MB limit.")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/documents")
async def upload_document(background: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db, scope="function")) -> dict:
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    try:
        data = await _read_limited(file, max_bytes)
        upload = validate_upload(file.filename or "document", data, max_bytes=max_bytes,
                                 max_docx_uncompressed=settings.max_docx_uncompressed_mb * 1024 * 1024)
    except UploadRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()
    doc = create_document(db, filename=upload.filename, kind=upload.kind, size=len(upload.data))
    db.commit()
    background.add_task(process_upload, doc.id, upload.kind, upload.data)
    return serialize_document(db, doc)


@router.post("/documents/text")
def paste_document(body: PasteIn, background: BackgroundTasks, db: Session = Depends(get_db, scope="function")) -> dict:
    doc = create_document(db, filename=f"{body.title[:100]}.md", kind="md", size=len(body.content.encode()), origin="pasted")
    db.commit()
    background.add_task(finalize_document, doc.id, body.content.replace("\r\n", "\n"), source="original",
                        note="Pasted text")
    return serialize_document(db, doc)


@router.get("/documents")
def list_documents(db: Session = Depends(get_db, scope="function")) -> list[dict]:
    return [serialize_document(db, d) for d in db.scalars(select(Document).order_by(Document.updated_at.desc()).limit(200))]


@router.get("/documents/{doc_id}")
def get_document(doc_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    doc = _get_doc(db, doc_id)
    data = serialize_document(db, doc, with_content=True)
    data["changesets"] = [
        {k: v for k, v in serialize_changeset(cs).items() if k != "changes"}
        for cs in db.scalars(select(ChangeSet).where(ChangeSet.document_id == doc_id).order_by(ChangeSet.created_at.desc()))
    ]
    return data


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    doc = _get_doc(db, doc_id)
    get_index().remove_where("docs", "document_id", doc_id)
    db.delete(doc)
    return {"deleted": doc_id}


@router.get("/documents/{doc_id}/versions/{version_id}")
def get_version(doc_id: str, version_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    v = db.get(DocumentVersion, version_id)
    if not v or v.document_id != doc_id:
        raise HTTPException(404, "Version not found")
    return {"id": v.id, "version_no": v.version_no, "source": v.source, "note": v.note, "content": v.content}


@router.get("/documents/{doc_id}/versions/{version_id}/diff")
def diff_version(doc_id: str, version_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    doc = _get_doc(db, doc_id)
    v = db.get(DocumentVersion, version_id)
    if not v or v.document_id != doc_id:
        raise HTTPException(404, "Version not found")
    current = current_version(db, doc)
    return {"from": v.version_no, "to": current.version_no, "diff": word_diff(v.content, current.content)}


@router.post("/documents/{doc_id}/versions")
def save_manual_version(doc_id: str, body: VersionIn, db: Session = Depends(get_db, scope="function")) -> dict:
    doc = _get_doc(db, doc_id)
    if current_version(db, doc).content == body.content:
        raise HTTPException(409, "No change to save.")
    add_version(db, doc, body.content, "manual_edit", body.note or "Manual edit")
    refresh_after_new_version(db, doc)
    return serialize_document(db, doc, with_content=True)


@router.post("/documents/{doc_id}/restore/{version_id}")
def restore_version(doc_id: str, version_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    doc = _get_doc(db, doc_id)
    v = db.get(DocumentVersion, version_id)
    if not v or v.document_id != doc_id:
        raise HTTPException(404, "Version not found")
    add_version(db, doc, v.content, "restored", f"Restored from version {v.version_no}")
    refresh_after_new_version(db, doc)
    return serialize_document(db, doc, with_content=True)


@router.get("/documents/{doc_id}/export")
def export(doc_id: str, format: str = "docx", version_id: str | None = None, db: Session = Depends(get_db, scope="function")) -> Response:
    if format not in EXPORT_TYPES:
        raise HTTPException(400, "format must be one of: " + ", ".join(EXPORT_TYPES))
    doc = _get_doc(db, doc_id)
    version = db.get(DocumentVersion, version_id) if version_id else current_version(db, doc)
    if version is None or version.document_id != doc_id:
        raise HTTPException(404, "Version not found")
    footer = f"DocAgent · {doc.title[:60]} · v{version.version_no}"
    data = export_document(version.content, doc.title or doc.filename, format, footer)
    stem = re.sub(r"[^\w\- ]+", "", doc.title or "document").strip()[:60] or "document"
    filename = f"{stem}-v{version.version_no}.{format}"
    return Response(content=data, media_type=EXPORT_TYPES[format], headers={
        "Content-Disposition": f"attachment; filename=\"{filename.encode('ascii', 'ignore').decode() or 'document'}\"; "
                               f"filename*=UTF-8''{quote(filename)}"})


# ------------------------------------------------------------------ change sets
@router.get("/documents/{doc_id}/changesets")
def list_changesets(doc_id: str, db: Session = Depends(get_db, scope="function")) -> list[dict]:
    _get_doc(db, doc_id)
    return [{k: v for k, v in serialize_changeset(cs).items() if k != "changes"}
            for cs in db.scalars(select(ChangeSet).where(ChangeSet.document_id == doc_id).order_by(ChangeSet.created_at.desc()))]


def _get_cs(db: Session, cs_id: str) -> ChangeSet:
    cs = db.get(ChangeSet, cs_id)
    if not cs:
        raise HTTPException(404, "Change set not found")
    return cs


@router.get("/changesets/{cs_id}")
def get_changeset(cs_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    cs = _get_cs(db, cs_id)
    base = db.get(DocumentVersion, cs.base_version_id)
    data = serialize_changeset(cs, base.content if base else None)
    data["base_content"] = base.content if base else ""
    doc = db.get(Document, cs.document_id)
    data["document_title"] = doc.title if doc else ""
    data["is_current_base"] = bool(doc and current_version(db, doc).id == cs.base_version_id)
    return data


@router.patch("/changesets/{cs_id}/changes/{change_id}")
def update_change(cs_id: str, change_id: str, body: ChangeUpdate, db: Session = Depends(get_db, scope="function")) -> dict:
    change = db.get(Change, change_id)
    if not change or change.changeset_id != cs_id:
        raise HTTPException(404, "Change not found")
    try:
        set_change_status(change, body.status, body.final_text)
    except ChangeConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.flush()
    return get_changeset(cs_id, db)


@router.post("/changesets/{cs_id}/bulk")
def bulk_update(cs_id: str, body: BulkUpdate, db: Session = Depends(get_db, scope="function")) -> dict:
    cs = _get_cs(db, cs_id)
    if cs.status != "open":
        raise HTTPException(409, "This change set is closed.")
    for change in cs.changes:
        set_change_status(change, body.status)
    db.flush()
    return get_changeset(cs_id, db)


@router.post("/changesets/{cs_id}/apply")
def apply(cs_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    cs = _get_cs(db, cs_id)
    try:
        version = apply_changeset(db, cs)
    except ChangeConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    doc = db.get(Document, cs.document_id)
    refresh_after_new_version(db, doc)
    return {"changeset": get_changeset(cs_id, db), "version": {"id": version.id, "version_no": version.version_no},
            "document": serialize_document(db, doc, with_content=True)}


@router.post("/changesets/{cs_id}/discard")
def discard(cs_id: str, db: Session = Depends(get_db, scope="function")) -> dict:
    cs = _get_cs(db, cs_id)
    if cs.status != "open":
        raise HTTPException(409, "This change set is closed.")
    cs.status = "discarded"
    return get_changeset(cs_id, db)
