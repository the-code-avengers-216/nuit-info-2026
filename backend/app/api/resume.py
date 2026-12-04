"""Resume test: adapt an uploaded CV to the format of a chosen year. The CV is not stored."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.api.documents import _read_limited
from app.core.config import get_settings
from app.core.security import UploadRejected, validate_upload
from app.document_processing.extractors import extract_markdown
from app.llm.factory import get_provider
from app.services import resume

router = APIRouter(prefix="/api/resume", tags=["resume"])


@router.post("/adapt")
async def adapt_resume(file: UploadFile = File(...), year: int = Form(..., ge=2006, le=2046),
                       language: str | None = Form(default=None, pattern="^(fr|en)$")) -> dict:
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    try:
        data = await _read_limited(file, max_bytes)
        upload = validate_upload(file.filename or "cv", data, max_bytes=max_bytes,
                                 max_docx_uncompressed=settings.max_docx_uncompressed_mb * 1024 * 1024)
        text = extract_markdown(upload.kind, upload.data, max_pdf_pages=10)
    except UploadRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - unreadable file
        raise HTTPException(status_code=422, detail="The CV could not be read.") from exc
    finally:
        await file.close()
    if len(text.strip()) < 40:
        raise HTTPException(status_code=422, detail="No readable text found in this CV (a scanned image is not supported).")
    return await resume.adapt(upload.filename, text.strip(), year, get_provider(), language)
