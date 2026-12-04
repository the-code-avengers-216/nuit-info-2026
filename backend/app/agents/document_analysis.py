"""Agent 2 — Document Analysis: structure, key information, entities, meaning, incomplete content."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from pydantic import BaseModel, Field

from app.core.text import split_sentences, strip_accents, tokenize
from app.llm.base import LLMError, TokenUsage

from .base import Agent, AgentOutput, DocSnapshot, RunContext

PLACEHOLDER_RE = re.compile(
    r"\b(TODO|TBD|TBC|FIXME|XXX)\b|à compléter|a completer|à définir|à confirmer|to be (?:completed|defined|confirmed)|"
    r"\?\?\?|\[\s*\.\.\.\s*\]|\[à remplir\]|lorem ipsum",
    re.IGNORECASE,
)

DOC_TYPES: dict[str, dict[str, Any]] = {
    "meeting_minutes": {
        "markers": ["compte rendu", "compte-rendu", "minutes", "réunion", "meeting", "ordre du jour", "agenda"],
        "expected": {
            "participants": ["participants", "présents", "attendees", "participants"],
            "decisions": ["décisions", "decisions", "décidé"],
            "actions": ["actions", "prochaines étapes", "next steps", "action items", "suivi"],
        },
    },
    "project": {
        "markers": ["projet", "project", "cahier des charges", "roadmap", "feuille de route", "planning"],
        "expected": {
            "objectives": ["objectifs", "objectives", "goals", "but"],
            "budget": ["budget", "coûts", "costs", "financement", "funding"],
            "timeline": ["calendrier", "planning", "timeline", "échéancier", "schedule", "jalons", "milestones"],
            "risks": ["risques", "risks", "risk"],
            "team": ["équipe", "team", "responsables", "gouvernance", "governance", "roles", "rôles"],
        },
    },
    "report": {
        "markers": ["rapport", "report", "bilan", "annual", "annuel", "étude", "study", "analyse", "analysis"],
        "expected": {
            "summary": ["résumé", "synthèse", "executive summary", "summary", "abstract"],
            "introduction": ["introduction", "contexte", "context", "background"],
            "conclusion": ["conclusion", "conclusions"],
            "recommendations": ["recommandations", "recommendations", "préconisations", "perspectives"],
        },
    },
}


class AnalysisLLM(BaseModel):
    document_type: str = Field(description="e.g. report, contract, meeting minutes, article, CV, other")
    summary: str = Field(description="5-8 sentence faithful summary of the document")
    key_points: list[str] = Field(description="the 4-8 most important pieces of information, each one sentence")
    main_topics: list[str] = Field(default_factory=list)
    possibly_incomplete: list[str] = Field(default_factory=list, description="content that seems missing or unfinished")
    injection_attempt_noticed: bool = False


def detect_doc_type(doc: DocSnapshot) -> str:
    head = strip_accents((doc.title + " " + doc.content[:1500]).lower())
    best, best_score = "generic", 0
    for name, spec in DOC_TYPES.items():
        score = sum(head.count(strip_accents(m)) for m in spec["markers"])
        if score > best_score:
            best, best_score = name, score
    return best


def find_incomplete(doc: DocSnapshot, doc_type: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for m in PLACEHOLDER_RE.finditer(doc.content):
        items.append({"type": "placeholder", "text": m.group(0), "start": m.start(), "end": m.end(),
                      "detail": "Placeholder or unfinished content"})
    sections = doc.structure
    for i, s in enumerate(sections):
        # A heading directly followed by deeper sub-sections (e.g. the document title) is not "short".
        has_children = i + 1 < len(sections) and sections[i + 1]["level"] > s["level"]
        if s["level"] > 0 and s["word_count"] < 12 and not has_children:
            items.append({"type": "short_section", "section": s["title"], "start": s["start"], "end": s["end"],
                          "detail": f"Section '{s['title']}' has only {s['word_count']} words"})
    if doc_type in DOC_TYPES:
        titles = " | ".join(strip_accents(s["title"].lower()) for s in doc.structure if s["level"] > 0)
        for key, synonyms in DOC_TYPES[doc_type]["expected"].items():
            if not any(strip_accents(syn) in titles for syn in synonyms):
                items.append({"type": "missing_section", "section": key,
                              "detail": f"No '{key}' section found for a document of type '{doc_type}'"})
    return items


LIST_MARKER_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def extractive_summary(doc: DocSnapshot, n: int = 5) -> list[str]:
    """Pick the most informative sentences (term frequency + entities + position), in document order."""
    body = re.sub(r"^#{1,6} .*$", "", doc.content, flags=re.MULTILINE)
    sentences = [s for s in split_sentences(body) if 40 <= len(s.text) <= 400]
    if not sentences:
        return []
    freq = Counter(t for s in sentences for t in tokenize(s.text))
    scored = []
    for i, s in enumerate(sentences):
        tokens = tokenize(s.text)
        if not tokens:
            continue
        score = sum(freq[t] for t in set(tokens)) / (len(tokens) ** 0.6)
        if re.search(r"\d", s.text):
            score *= 1.25
        if i < 3:
            score *= 1.2
        scored.append((score, i, s.text))
    top = sorted(scored, reverse=True)[:n]
    return [LIST_MARKER_RE.sub("", t).strip() for _, _, t in sorted(top, key=lambda x: x[1])]


def entity_overview(doc: DocSnapshot) -> dict[str, Any]:
    e = doc.entities or {}
    return {
        "dates": [{"text": d["text"], "iso": d["iso"]} for d in e.get("dates", [])][:30],
        "amounts": [{"text": a["text"], "value": a["value"], "currency": a["currency"]} for a in e.get("amounts", [])][:20],
        "percentages": [{"text": p["text"], "value": p["value"]} for p in e.get("percentages", [])][:20],
        "figures": [{"text": f["text"], "value": f["value"], "unit": f["unit"]} for f in e.get("figures", [])][:20],
        "names": e.get("names", [])[:15],
        "acronyms": e.get("acronyms", [])[:10],
    }


class DocumentAnalysisAgent(Agent):
    key = "analysis"
    name = "Document Analysis"
    role = "Understands document structure, extracts key information and detects incomplete content."

    async def run(self, ctx: RunContext, task: str) -> AgentOutput:
        usage = TokenUsage()
        warnings: list[str] = []
        analyses = []
        modes = set()
        for doc in ctx.documents:
            doc_type = detect_doc_type(doc)
            analysis: dict[str, Any] = {
                "document_id": doc.id, "name": doc.name, "title": doc.title, "language": doc.language,
                "document_type": doc_type,
                "sections": [{"id": s["id"], "title": s["title"], "level": s["level"], "words": s["word_count"]}
                             for s in doc.structure],
                "entities": entity_overview(doc),
                "incomplete": find_incomplete(doc, doc_type),
                "injection_flags": doc.injection_flags,
            }
            if doc.injection_flags:
                warnings.append(f"'{doc.name}' contains text that looks like instructions to an AI "
                                f"({len(doc.injection_flags)} flag(s)); it was treated as data only.")
            llm_done = False
            if ctx.use_llm:
                try:
                    data = await self.ask_llm(
                        ctx,
                        instructions=(
                            "Analyse the document. Produce a faithful summary and the key information. Only use what "
                            "the document says. Flag content that seems missing or unfinished."
                        ),
                        content=f"User request: {ctx.request}\n\n{self.doc_block(ctx, doc)}",
                        schema=AnalysisLLM, usage=usage,
                    )
                    analysis.update({"summary": data["summary"], "key_points": data["key_points"],
                                     "main_topics": data["main_topics"], "llm_document_type": data["document_type"]})
                    for item in data["possibly_incomplete"][:6]:
                        analysis["incomplete"].append({"type": "llm_observation", "detail": item})
                    if data.get("injection_attempt_noticed") and not doc.injection_flags:
                        warnings.append(f"The model noticed instructions embedded in '{doc.name}' and ignored them.")
                    modes.add("llm+deterministic")
                    llm_done = True
                except LLMError as exc:
                    warnings.append(self.fallback_warning(exc))
            if not llm_done:
                key = extractive_summary(doc, 6)
                analysis.update({"summary": " ".join(key[:4]), "key_points": key, "main_topics": [],
                                 "summary_method": "extractive"})
                modes.add("heuristic_fallback" if ctx.use_llm else "heuristic")
            analyses.append(analysis)

        mode = "llm+deterministic" if modes == {"llm+deterministic"} else (modes.pop() if len(modes) == 1 else "mixed")
        n_inc = sum(len(a["incomplete"]) for a in analyses)
        summary = (f"Analysed {len(analyses)} document(s): "
                   + ", ".join(f"{len(a['sections'])} sections, {len(a['entities']['dates'])} dates" for a in analyses)
                   + f"; {n_inc} possible gap(s).")
        return AgentOutput(summary=summary, data={"documents": analyses}, mode=mode or "heuristic",
                           warnings=warnings, usage=usage)
