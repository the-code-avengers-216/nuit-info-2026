"""Executable demo scenarios. Loading a scenario only prepares inputs (uploads a sample document through the real
pipeline and returns a suggested prompt); every result is then produced by the actual agents."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import validate_upload
from app.database.db import get_db
from app.services.documents import create_document, process_upload, serialize_document
from app.services.export import export_document

router = APIRouter(prefix="/api/demo", tags=["demo"])

SCENARIOS = [
    {
        "id": "prompt_correction", "number": 1, "action": "chat", "check_prompt": True, "file": None,
        "title": {"fr": "Correction de la demande", "en": "Prompt correction"},
        "description": {"fr": "Une demande mal formulée : l'agent Rédaction propose une version corrigée, que vous acceptez, refusez ou modifiez.",
                        "en": "A poorly written request: the Writing agent proposes a corrected version you accept, reject or edit."},
        "prompt": {"fr": "je veux un rapport sur les evenements economiques en tunisie entre 2010 et 2020 avec des informations importantes",
                   "en": "I need a report about the economic events in tunisia between 2010 and 2020 with some important informations."},
    },
    {
        "id": "document_analysis", "number": 2, "action": "chat", "file": ("atlas_rapport_annuel_2024.md", "docx"),
        "title": {"fr": "Analyse de document", "en": "Document analysis"},
        "description": {"fr": "Import d'un rapport annuel (DOCX) : structure, informations clés, dates et chiffres.",
                        "en": "Upload an annual report (DOCX): structure, key information, dates and figures."},
        "prompt": {"fr": "Résume ce document et identifie les informations les plus importantes.",
                   "en": "Summarize this document and identify the most important information."},
    },
    {
        "id": "contradictions", "number": 3, "action": "chat", "file": ("projet_horizon_note_de_cadrage.md", "pdf"),
        "title": {"fr": "Détection de contradictions", "en": "Contradiction detection"},
        "description": {"fr": "Une note de cadrage (PDF) avec des dates et chiffres incohérents — et une tentative d'injection de prompt.",
                        "en": "A project brief (PDF) with inconsistent dates and figures — and a prompt-injection attempt."},
        "prompt": {"fr": "Trouve les contradictions et les incohérences de dates ou de chiffres dans ce document.",
                   "en": "Find the contradictions and inconsistent dates or figures in this document."},
    },
    {
        "id": "knowledge", "number": 4, "action": "chat", "file": None,
        "title": {"fr": "Enrichissement par la base de connaissances", "en": "Knowledge enrichment"},
        "description": {"fr": "Recherche d'événements historiques traçables (2006–2046), faits et prévisions distingués.",
                        "en": "Traceable historical events (2006–2046), facts and forecasts kept apart."},
        "prompt": {"fr": "Quels sont les événements politiques et économiques majeurs en Tunisie entre 2010 et 2020 ?",
                   "en": "What were the major political and economic events in Tunisia between 2010 and 2020?"},
    },
    {
        "id": "report", "number": 5, "action": "report", "file": ("atlas_rapport_annuel_2024.md", "docx"),
        "title": {"fr": "Génération de rapport", "en": "Report generation"},
        "description": {"fr": "Rapport structuré combinant le document importé et la base de connaissances, avec relecture finale.",
                        "en": "Structured report combining the uploaded document and the knowledge base, with final review."},
        "prompt": {"fr": "Atlas Logistique dans le contexte économique et politique de la Tunisie depuis 2011",
                   "en": "Atlas Logistique in the economic and political context of Tunisia since 2011"},
        "report": {"fr": {"title": "Atlas Logistique et son environnement (2011–2024)", "audience": "comité de direction",
                          "length": "medium", "style": "professionnel"},
                   "en": {"title": "Atlas Logistique and its environment (2011–2024)", "audience": "executive committee",
                          "length": "medium", "style": "professional"}},
    },
    {
        "id": "review", "number": 6, "action": "chat", "file": ("compte_rendu_a_corriger.md", "txt"),
        "title": {"fr": "Relecture humaine", "en": "Human review"},
        "description": {"fr": "Corrections proposées sur un compte rendu : acceptez-en certaines, refusez les autres, exportez.",
                        "en": "Proposed corrections on meeting minutes: accept some, reject others, export."},
        "prompt": {"fr": "Corrige les fautes d'orthographe et de grammaire de ce document.",
                   "en": "Correct the spelling and grammar mistakes in this document."},
    },
]


@router.get("/scenarios")
def scenarios() -> list[dict]:
    return [{k: v for k, v in s.items() if k != "file"} | {"file": {"name": s["file"][0], "format": s["file"][1]}
                                                          if s["file"] else None} for s in SCENARIOS]


@router.post("/scenarios/{scenario_id}/load")
def load(scenario_id: str, background: BackgroundTasks, db: Session = Depends(get_db, scope="function")) -> dict:
    scenario = next((s for s in SCENARIOS if s["id"] == scenario_id), None)
    if scenario is None:
        raise HTTPException(404, "Unknown scenario")
    documents = []
    if scenario["file"]:
        settings = get_settings()
        name, fmt = scenario["file"]
        path = settings.demo_dir / name
        if not path.exists():
            raise HTTPException(500, f"Demo file missing: {name}")
        markdown = path.read_text(encoding="utf-8")
        title = markdown.splitlines()[0].lstrip("# ").strip()
        # Convert the sample to the scenario's format, then go through the REAL upload validation + extraction.
        data = export_document(markdown, title, fmt)
        filename = name.rsplit(".", 1)[0] + "." + fmt
        upload = validate_upload(filename, data, max_bytes=settings.max_upload_mb * 1024 * 1024,
                                 max_docx_uncompressed=settings.max_docx_uncompressed_mb * 1024 * 1024)
        doc = create_document(db, filename=upload.filename, kind=upload.kind, size=len(upload.data), origin="demo")
        db.commit()
        background.add_task(process_upload, doc.id, upload.kind, upload.data)
        documents.append(serialize_document(db, doc))
    return {"scenario": scenario_id, "documents": documents}
