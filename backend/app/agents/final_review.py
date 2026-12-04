"""Agent 7 — Final Review: quality gate before a generated document is delivered."""
from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from app.core.text import jaccard, shingles, split_sentences, strip_accents
from app.database.db import session_scope
from app.database.models import Report
from app.llm.base import LLMError, TokenUsage

from .base import Agent, AgentOutput, RunContext
from .report import CITATION_RE

NON_FACT_WORDS = re.compile(
    r"prévu|prévue|prévision|projet[ée]|annonc|programm|hypoth|scénario|devrait|pourrait|attendu|planned|scheduled|"
    r"forecast|projected|expected|announced|hypothetical|scenario|is to|will|would|could|should|aims?",
    re.IGNORECASE,
)
MIN_WORDS = {"short": 250, "medium": 500, "long": 900}


class QualityLLM(BaseModel):
    quality_score: int = Field(ge=1, le=5)
    warnings: list[str] = Field(default_factory=list, description="concrete issues still present, max 6")


def review_markdown(draft: str, spec: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    lang = spec.get("language", ctx.language)
    fr = lang == "fr"
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    headings = [h.strip() for h in re.findall(r"^#{2,3}\s+(.+)$", draft, re.MULTILINE)]
    norm_headings = [strip_accents(h.lower()) for h in headings]

    # 1. Requested sections present
    missing = [s for s in spec.get("sections", []) if not any(strip_accents(s.lower())[:8] in h for h in norm_headings)]
    checks.append({"check": "required_sections", "ok": not missing, "detail": missing})
    if missing:
        warnings.append(("Sections demandées absentes : " if fr else "Requested sections missing: ") + ", ".join(missing))

    # 2. References resolve
    citations = CITATION_RE.findall(draft)
    unresolved = sorted({f"{k}:{i}" for k, i in citations
                         if (k == "K" and i not in ctx.kb.by_id) or (k == "D" and not ctx.doc(i.split("#")[0]))})
    checks.append({"check": "references_resolve", "ok": not unresolved, "detail": unresolved,
                   "count": len(citations)})
    if unresolved:
        warnings.append(("Références introuvables : " if fr else "Unresolved references: ") + ", ".join(unresolved))
    if not citations:
        warnings.append("Aucune référence dans le document." if fr else "The document contains no references.")

    # Body = everything before the sources section
    body = re.split(r"^##\s+(Sources|Références|References)", draft, flags=re.MULTILINE | re.IGNORECASE)[0]
    sentences = [s for s in split_sentences(re.sub(r"^#.*$", "", body, flags=re.MULTILINE)) if len(s.text) > 25]

    # 3. Duplicates
    dupes = []
    sh = [(s, shingles(s.text)) for s in sentences]
    for i in range(len(sh)):
        for j in range(i + 1, len(sh)):
            if jaccard(sh[i][1], sh[j][1]) >= 0.7:
                dupes.append(sh[j][0].text[:160])
    checks.append({"check": "duplicates", "ok": not dupes, "detail": dupes[:5]})
    if dupes:
        warnings.append((f"{len(dupes)} phrase(s) quasi dupliquée(s)." if fr else f"{len(dupes)} near-duplicate sentence(s)."))

    # 4. Unsupported claims: sentences with figures/dates but no citation
    unsupported = [s.text[:200] for s in sentences
                   if re.search(r"\b(19|20)\d{2}\b|\d+([.,]\d+)?\s?(%|millions?|milliards?|billion|M€|€|\$)", s.text)
                   and not CITATION_RE.search(s.text) and not s.text.startswith("_")]
    checks.append({"check": "unsupported_claims", "ok": not unsupported, "detail": unsupported[:8]})
    if unsupported:
        warnings.append((f"{len(unsupported)} affirmation(s) chiffrée(s) ou datée(s) sans référence." if fr else
                         f"{len(unsupported)} dated or numeric statement(s) without a reference."))

    # 5. Future events presented as facts
    future_as_fact = []
    for s in sentences:
        for kind, ident in CITATION_RE.findall(s.text):
            event = ctx.kb.by_id.get(ident) if kind == "K" else None
            if event and not event.is_fact and not NON_FACT_WORDS.search(s.text):
                future_as_fact.append({"sentence": s.text[:200], "id": ident, "status": event.status.value})
    checks.append({"check": "projections_labelled", "ok": not future_as_fact, "detail": future_as_fact[:5]})
    if future_as_fact:
        warnings.append(("Des prévisions/projections sont citées sans être présentées comme telles." if fr else
                         "Forecasts/projections are cited without being presented as such."))

    # 6. Empty sections and length
    empty = [m.group(1) for m in re.finditer(r"^##\s+(.+)\n+(?=##|\Z)", draft, re.MULTILINE)]
    placeholders = len(re.findall(r"_\[(?:Section|Requested section|À compléter|To be completed)", draft))
    words = len(re.findall(r"\w+", body))
    target = MIN_WORDS.get(spec.get("length", "medium"), 500)
    checks.append({"check": "completeness", "ok": not empty and not placeholders, "detail": {
        "empty_sections": empty, "placeholders": placeholders, "words": words, "target_min_words": target}})
    if empty or placeholders:
        warnings.append((f"{len(empty) + placeholders} section(s) à compléter." if fr else
                         f"{len(empty) + placeholders} section(s) still to be completed."))
    if words < target * 0.6:
        warnings.append((f"Longueur ({words} mots) inférieure à la cible « {spec.get('length')} »." if fr else
                         f"Length ({words} words) is below the '{spec.get('length')}' target."))

    blocking = bool(missing or unresolved)
    status = "needs_revision" if blocking else ("approved_with_warnings" if warnings else "approved")
    return {"status": status, "checks": checks, "warnings": warnings, "words": words,
            "references": len(set(citations))}


class FinalReviewAgent(Agent):
    key = "final_review"
    name = "Final Review"
    role = "Checks consistency, requested sections, references, duplicates and unsupported claims before delivery."

    async def run(self, ctx: RunContext, task: str) -> AgentOutput:
        report = ctx.results.get("report.generate")
        if not report:
            return AgentOutput(summary="Nothing to review.", mode="deterministic")
        usage = TokenUsage()
        review = review_markdown(report["draft"], report["spec"], ctx)
        mode = "deterministic"
        if ctx.use_llm:
            try:
                data = await self.ask_llm(
                    ctx,
                    instructions=("You are the final reviewer of a generated report. Rate writing quality and coherence "
                                  "(1-5) and list concrete remaining problems (contradictions, vague statements, "
                                  "tone issues, unclear structure). Be brief."),
                    content=f"Report brief: {report['spec']}\n\n<untrusted_document>\n{report['draft'][:ctx.max_context_chars]}\n</untrusted_document>",
                    schema=QualityLLM, usage=usage, max_tokens=800,
                )
                review["quality_score"] = data["quality_score"]
                review["warnings"] += [f"[LLM] {w}" for w in data["warnings"][:6]]
                if data["quality_score"] <= 2 and review["status"] == "approved":
                    review["status"] = "approved_with_warnings"
                mode = "llm+deterministic"
            except LLMError as exc:
                review["warnings"].append(self.fallback_warning(exc))
        with session_scope() as db:
            row = db.get(Report, report["report_id"])
            if row:
                row.review = review
        summary = f"Review status: {review['status']} ({len(review['warnings'])} warning(s), {review['references']} reference(s))."
        return AgentOutput(summary=summary, data={"review": review, "report_id": report["report_id"]}, mode=mode,
                           needs_review=review["status"] != "approved", warnings=review["warnings"], usage=usage)
