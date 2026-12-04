"""Agent 5 — Knowledge & Research: retrieves traceable facts from the knowledge base and passages from documents."""
from __future__ import annotations

import re
from typing import Any

from app.core.text import strip_accents, tokenize
from app.database.db import session_scope
from app.database.models import Document
from app.knowledge.schema import KBEvent

from .base import Agent, AgentOutput, RunContext

CATEGORY_HINTS = {
    "economy": ["econom", "financ", "inflation", "pib", "gdp", "bank", "banque", "trade", "commerce", "crise", "crisis", "fmi", "imf", "euro"],
    "politics": ["politi", "election", "élection", "revolution", "révolution", "gouvern", "govern", "constitution", "president", "président", "war", "guerre"],
    "artificial_intelligence": ["ia ", " ai ", "intelligence artificielle", "artificial intelligence", "machine learning", "llm", "chatgpt", "ai act"],
    "science_technology": ["technolog", "science", "internet", "smartphone", "numérique", "digital"],
    "environment_climate": ["climat", "climate", "environ", "cop", "carbon", "carbone", "emission", "émission"],
    "health": ["santé", "health", "pandem", "covid", "vaccin", "oms", "épidém", "epidem"],
    "space": ["space", "espace", "spatial", "nasa", "esa", "lune", "moon", "mars", "satellite", "artemis"],
    "education": ["éducation", "education", "école", "school", "université", "university", "pisa"],
    "sports": ["sport", "olymp", "coupe du monde", "world cup", "fifa", "jeux"],
    "culture_society": ["culture", "société", "society", "social", "population", "unesco"],
    "international_organizations": ["onu", "united nations", "nations unies", "union européenne", "european union", "otan", "nato", "g20", "brics", "union africaine"],
}

SCOPE_ALIASES = {
    "tunisia": ["tunisia", "tunisie", "tunisian", "tunisien"], "france": ["france", "français", "french"],
    "morocco": ["morocco", "maroc"], "algeria": ["algeria", "algérie"], "egypt": ["egypt", "égypte"],
    "libya": ["libya", "libye"], "european union": ["european union", "union européenne", " ue ", " eu "],
    "united states": ["united states", "états-unis", "usa", "u.s."], "china": ["china", "chine"],
    "united kingdom": ["united kingdom", "royaume-uni", " uk ", "britain"], "africa": ["africa", "afrique"],
    "middle east": ["middle east", "moyen-orient"], "global": ["world", "monde", "global", "mondial", "international"],
}

RANGE_RE = re.compile(r"\b(?:between|from|de|entre|du)\s+((?:19|20)\d{2})\s+(?:and|to|à|a|et|au|-)\s+((?:19|20)\d{2})\b", re.I)
YEAR_ONLY_RE = re.compile(r"\b((?:19|20)\d{2})\b")


def parse_query_filters(text: str) -> dict[str, Any]:
    low = " " + strip_accents(text.lower()) + " "
    filters: dict[str, Any] = {}
    m = RANGE_RE.search(text)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        filters["year_from"], filters["year_to"] = min(a, b), max(a, b)
    else:
        years = sorted({int(y) for y in YEAR_ONLY_RE.findall(text)})
        if len(years) == 1:
            filters["year_from"] = filters["year_to"] = years[0]
        elif len(years) > 1:
            filters["year_from"], filters["year_to"] = years[0], years[-1]
    scopes = [k for k, aliases in SCOPE_ALIASES.items() if any(strip_accents(a) in low for a in aliases)]
    if scopes:
        filters["scopes"] = scopes
    cats = [c for c, hints in CATEGORY_HINTS.items() if any(strip_accents(h) in low for h in hints)]
    if cats:
        filters["categories"] = cats
    return filters


def _scope_match(event: KBEvent, scopes: list[str]) -> bool:
    text = strip_accents((event.scope + " " + " ".join(event.tags) + " " + event.title).lower())
    return any(any(strip_accents(a.strip()) in text for a in SCOPE_ALIASES[s]) for s in scopes)


def search_events(ctx: RunContext, query: str, *, k: int = 12, filters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    filters = filters if filters is not None else parse_query_filters(query)
    hits = ctx.index.search("kb", query, k=60)
    scored: dict[str, tuple[float, str]] = {h.id: (h.score, h.retrieval) for h in hits}
    candidates = [ctx.kb.by_id[i] for i in scored if i in ctx.kb.by_id]

    # Structured filters (years, scope) are added as candidates too: "economic events in Tunisia 2010-2020"
    # must surface every matching record even if wording differs.
    yf, yt = filters.get("year_from"), filters.get("year_to")
    if filters.get("scopes"):
        for e in ctx.kb.filter(year_from=yf, year_to=yt):
            if _scope_match(e, filters["scopes"]) and e.id not in scored:
                scored[e.id] = (0.004, "filter")
                candidates.append(e)

    results = []
    for e in candidates:
        score, retrieval = scored[e.id]
        if yf is not None and ((e.end_date or e.start_date).year < yf or e.start_date.year > (yt or yf)):
            continue
        if filters.get("scopes"):
            if _scope_match(e, filters["scopes"]):
                score += 0.03
            elif "global" not in filters["scopes"]:
                score *= 0.35
        if filters.get("categories") and e.category.value in filters["categories"]:
            score += 0.015
        results.append((score, retrieval, e))
    results.sort(key=lambda x: x[0], reverse=True)
    return [{**e.citation(), "title_fr": e.title_fr, "description": e.description, "category": e.category.value, "scope": e.scope,
             "score": round(s, 4), "retrieval": r} for s, r, e in results[:k]]


def retrieve_passages(ctx: RunContext, query: str, k: int = 6) -> list[dict[str, Any]]:
    passages = []
    for doc in ctx.documents:
        for h in ctx.index.search("docs", query, k=k, where={"document_id": doc.id}):
            passages.append({"type": "document", "id": h.id, "document_id": doc.id, "document_name": doc.name,
                             "section": h.metadata.get("section"), "text": h.text[:900], "score": h.score,
                             "retrieval": h.retrieval})
    if not passages and ctx.documents:
        # No keyword overlap: fall back to the beginning of each document so answers stay grounded.
        for doc in ctx.documents:
            passages.append({"type": "document", "id": f"{doc.id}#0", "document_id": doc.id, "document_name": doc.name,
                             "section": doc.structure[0]["title"] if doc.structure else "", "text": doc.content[:900],
                             "score": 0, "retrieval": "fallback"})
    return sorted(passages, key=lambda p: p["score"], reverse=True)[: k * max(1, len(ctx.documents))]


def _prefixes(text: str) -> set[str]:
    return {t[:5] for t in tokenize(text) if len(t) >= 4 and not t.isdigit()}


def search_library(ctx: RunContext, query: str, k: int = 4) -> list[dict[str, Any]]:
    """Passages from every document the user has added (their own sources), for questions asked without attaching
    one. Generated reports are excluded, and a passage must share real words with the question."""
    hits = ctx.index.search("docs", query, k=k * 4)
    ids = {h.metadata.get("document_id") for h in hits if h.metadata.get("document_id")}
    if not ids:
        return []
    with session_scope() as db:
        names = {d.id: d.title or d.filename for d in db.query(Document).filter(Document.id.in_(ids)).all()
                 if d.status == "ready" and d.origin != "generated"}
    wanted = _prefixes(query)
    out = []
    for h in hits:
        doc_id = h.metadata.get("document_id")
        if doc_id not in names or not wanted or len(wanted & _prefixes(h.text)) < min(2, len(wanted)):
            continue
        out.append({"type": "document", "id": h.id, "document_id": doc_id, "document_name": names[doc_id],
                    "section": h.metadata.get("section"), "text": h.text[:900], "score": h.score,
                    "retrieval": h.retrieval, "library": True})
    return out[:k]


class KnowledgeAgent(Agent):
    key = "knowledge"
    name = "Knowledge & Research"
    role = "Searches the knowledge base (2006–2046) and the documents, returning traceable sources."

    async def run(self, ctx: RunContext, task: str) -> AgentOutput:
        query = ctx.params.get("subject") or ctx.request
        filters = parse_query_filters(query)
        k = {"short": 8, "medium": 14, "long": 22}.get(ctx.params.get("length", "medium"), 14)
        events = search_events(ctx, query, k=k, filters=filters)

        # Enrich with entities from the documents (e.g. "COVID-19", "Paris Agreement").
        if ctx.documents and task != "research_only":
            seen = {e["id"] for e in events}
            for doc in ctx.documents:
                terms = [n["text"] for n in (doc.entities or {}).get("names", [])[:8]]
                terms += [a["text"] for a in (doc.entities or {}).get("acronyms", [])[:6]]
                if terms:
                    for e in search_events(ctx, " ".join(terms), k=6, filters={}):
                        if e["id"] not in seen and e["score"] > 0.02:
                            events.append({**e, "matched_from": doc.name})
                            seen.add(e["id"])

        if ctx.documents:
            passages = retrieve_passages(ctx, query)
        else:  # no attachment: the user's previously added documents also count as sources
            passages = search_library(ctx, query) if ctx.intent == "kb_research" else []
        facts = sum(1 for e in events if e["status"] == "documented_fact")
        summary = (f"Retrieved {len(events)} knowledge-base record(s) ({facts} documented facts, "
                   f"{len(events) - facts} scheduled/forecast/scenario) and {len(passages)} document passage(s) "
                   f"using {ctx.index.mode} retrieval.")
        return AgentOutput(
            summary=summary,
            data={"events": events, "passages": passages, "filters": filters, "retrieval_mode": ctx.index.mode},
            mode="deterministic",
            warnings=[] if events or passages else ["No relevant record found in the knowledge base."],
        )
