"""Enrich the knowledge base from a user's document.

1. `propose`: extract the dated achievements / milestones of the document (2006–2046 only), then check each one
   against the knowledge base: already there, contradicted (with the correction), a future event told as done, or new.
2. `accept`: a person accepts or discards each proposal; accepted ones are validated again server-side
   (same rules as the curated base) and saved as `user_import` records.
Nothing is written before step 2.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date
from types import SimpleNamespace
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.agents.base import DocSnapshot
from app.agents.consistency import PAST_MARKERS, _strong_matches, kb_cross_check
from app.core.config import get_settings
from app.core.text import detect_language, split_sentences
from app.knowledge.schema import KB_MAX_DATE, KB_MIN_DATE, Category, KBEvent, Status
from app.knowledge.store import get_kb, save_user_events
from app.llm.base import LLMError, LLMProvider
from app.llm.prompts import system_prompt, wrap_document
from app.services.rag import get_index

log = logging.getLogger(__name__)
MAX_PROPOSALS = 25
YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")
ACHIEVEMENT = re.compile(
    r"\b(lanc\w*|déclar\w*|eu lieu|tenu\w*|déroul\w*|découv\w*|declared|held|took place|discovered|inaugur\w*|adopt\w*|sign\w*|remport\w*|gagn\w*|attei\w*|ouvert\w*|cré\w*|fond\w*|mis en service|"
    r"lancement|inauguration|adoption|signature|victoire|record|premi\w+|achev\w*|termin\w*|réalis\w*|obten\w*|"
    r"décroch\w*|élu\w*|annonc\w*|prévu\w*|programm\w*|ouvrira|accueill\w*|organis\w*|déploy\w*|livr\w*|"
    r"launch\w*|inaugurat\w*|adopted|signed|won|reached|opened|founded|created|completed|achieved|record|first|"
    r"elected|announced|scheduled|planned|will host|hosted|deployed|delivered|released)\b", re.IGNORECASE)
FUTURE_MARKERS = re.compile(
    r"\b(prévu\w*|programm\w*|sera|seront|devrait|devraient|ouvrira|accueillera|aura lieu|annonc\w*|projet\w*|"
    r"objectif|vise|d'ici|will|planned|scheduled|expected|aims?|by \d{4}|announced|projected)\b", re.IGNORECASE)
CATEGORY_HINTS = [
    ("sports", r"coupe|olymp|\bjo\b|champion|match|tournoi|médaill|cup|games|league|stade"),
    ("space", r"spatia|\blune\b|planète mars|vers mars|fusée|satellit|nasa|esa|artemis|orbite|space|moon|rocket"),
    ("artificial_intelligence", r"intelligence artificielle|\bia\b|\bai\b|chatgpt|modèle de langage|machine learning"),
    ("health", r"santé|vaccin|oms|pandém|hôpital|maladie|health|vaccine|disease|who\b"),
    ("environment_climate", r"climat|carbone|co2|énergie|renouvel|solaire|éolien|climate|carbon|energy|cop\d"),
    ("economy", r"économ|pib|inflation|bourse|banque|euro|dollar|entreprise|économie|gdp|market|bank"),
    ("politics", r"élection|président|gouvernement|parlement|loi|traité|election|government|parliament|law"),
    ("education", r"école|université|éducation|étudiant|school|universit|education|student"),
    ("international_organizations", r"\bonu\b|\bun\b|nations unies|union européenne|otan|nato|unesco|g20"),
    ("science_technology", r"technolog|scienti|internet|numérique|smartphone|réseau|research|digital"),
]


# ------------------------------------------------------------------------------------------------ LLM schemas
class ExtractedItem(BaseModel):
    title: str = Field(description="short title of the achievement / milestone, in the document's language")
    description: str = Field(description="one or two sentences, only what the document says")
    date: str = Field(description="YYYY, YYYY-MM or YYYY-MM-DD as precise as the document allows")
    category: Literal[tuple(c.value for c in Category)]  # type: ignore[valid-type]
    scope: str = Field(description="country, region or 'World'")
    done: bool = Field(description="true if the document presents it as already happened, false if planned/forecast")
    quote: str = Field(description="the sentence of the document it comes from, copied exactly")


class ExtractLLM(BaseModel):
    items: list[ExtractedItem]


class CheckItem(BaseModel):
    pid: str
    verdict: Literal["already_in_kb", "incorrect", "consistent", "not_in_kb"]
    kb_id: str = Field(default="", description="id of the knowledge-base record used, or empty")
    explanation: str = Field(description="one sentence for the user")
    corrected_title: str = ""
    corrected_description: str = ""
    corrected_date: str = Field(default="", description="YYYY, YYYY-MM or YYYY-MM-DD, empty if the date is right")


class CheckLLM(BaseModel):
    items: list[CheckItem]


# ------------------------------------------------------------------------------------------------ helpers
def parse_date(value: str) -> tuple[date, str] | None:
    m = re.match(r"^\s*(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", value or "")
    if not m:
        return None
    try:
        y, mo, d = int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1)
        return date(y, mo, d), ("day" if m.group(3) else "month" if m.group(2) else "year")
    except ValueError:
        return None


def _category(text: str) -> str:
    low = text.lower()
    return next((c for c, pattern in CATEGORY_HINTS if re.search(pattern, low)), "culture_society")


def _status(start: date, done: bool) -> str:
    cutoff = get_settings().kb_fact_cutoff
    if start <= cutoff:
        return Status.documented_fact.value if done else Status.announced.value
    return Status.announced.value


def _rules_extract(text: str, lang: str) -> list[dict[str, Any]]:
    out = []
    for s in split_sentences(text):
        sentence = re.sub(r"\s+", " ", s.text.strip().lstrip("#-*• ").strip())
        years = [int(y) for y in YEAR_RE.findall(sentence)]
        if not years or len(sentence) < 25 or not ACHIEVEMENT.search(sentence):
            continue
        core = re.sub(r"^(en|in|le|on)\s+[^,]{0,25}\d{4}\s*,\s*", "", sentence, flags=re.IGNORECASE)
        core = core[:1].upper() + core[1:]
        title = re.split(r"[;:(]| — ", core)[0].strip().rstrip(".")
        title = title if 12 <= len(title) <= 140 else sentence[:120].rstrip() + ("…" if len(sentence) > 120 else "")
        out.append({"title": title, "description": sentence, "date": str(years[0]), "category": _category(sentence),
                    "scope": "Monde" if lang == "fr" else "World", "done": bool(PAST_MARKERS.search(sentence)) or not FUTURE_MARKERS.search(sentence),
                    "quote": sentence})
    return out


async def _llm(provider: LLMProvider, instructions: str, content: str, schema: type[BaseModel], lang: str) -> dict:
    result = await provider.complete(
        [{"role": "system", "content": system_prompt(instructions, lang)}, {"role": "user", "content": content}],
        schema=schema, max_tokens=6000)
    assert result.data is not None
    return result.data


# ------------------------------------------------------------------------------------------------ propose
async def propose(filename: str, text: str, provider: LLMProvider) -> dict[str, Any]:
    lang = detect_language(text)
    fr = lang == "fr"
    kb, index = get_kb(), get_index()
    ctx = SimpleNamespace(kb=kb, index=index)  # what the consistency helpers need
    warnings: list[str] = []
    mode = "heuristic"
    raw = _rules_extract(text, lang)
    if not provider.is_mock:
        try:
            data = await _llm(
                provider,
                "Extract from the document the achievements, milestones and notable dated events (launches, "
                "inaugurations, records, victories, laws adopted, agreements signed, openings, discoveries, planned or "
                "announced milestones). Only items dated between 2006 and 2046; skip anything else, and skip vague or "
                "undated statements. Use only what the document says: do not add facts or correct them (another step "
                "verifies them). Keep the document's language. At most 25 items, most important first.",
                wrap_document("import", filename, text, get_settings().llm_max_context_chars),
                ExtractLLM, lang)
            raw, mode = [i for i in data.get("items", [])], "llm"
        except LLMError as exc:
            warnings.append(f"LLM unavailable ({exc.code}): {exc.user_message} Rule-based extraction was used.")
            mode = "heuristic_fallback"

    proposals, skipped = [], 0
    for item in raw:
        parsed = parse_date(item.get("date", ""))
        if not parsed or not (KB_MIN_DATE <= parsed[0] <= KB_MAX_DATE):
            skipped += 1
            continue
        start, precision = parsed
        if any(p["title"].lower() == item["title"].lower() and p["year"] == start.year for p in proposals):
            continue
        proposals.append({
            "pid": f"p{len(proposals) + 1}", "title": item["title"].strip(), "description": item["description"].strip(),
            "date": start.isoformat(), "date_precision": precision, "year": start.year,
            "category": item.get("category") if item.get("category") in Category._value2member_map_ else _category(item["title"]),
            "scope": (item.get("scope") or ("Monde" if fr else "World")).strip(), "status": _status(start, item.get("done", True)),
            "quote": item.get("quote", "").strip(), "verdict": "new", "explanation": "", "evidence": [], "correction": None,
        })
        if len(proposals) >= MAX_PROPOSALS:
            break

    for p in proposals:
        _deterministic_check(ctx, p, fr)
    if mode == "llm" and proposals:
        try:
            await _llm_check(ctx, provider, proposals, lang)
            mode = "llm+deterministic"
        except LLMError as exc:
            warnings.append(f"LLM unavailable ({exc.code}): {exc.user_message} Only the rule-based checks were applied.")
    for p in proposals:
        fix = p.get("correction") or {}
        if fix.get("status") == p["status"]:
            fix.pop("status")
        p["correction"] = fix or None
        # The corrected version of the same event is already a record: adding it again would duplicate it.
        same_event = p["verdict"] in ("incorrect", "future_as_fact") and p["evidence"] and p["verdict"] != "new"
        p["default_action"] = "discard" if p["verdict"] == "already_in_kb" or same_event else "accept"
        if same_event:
            p["explanation"] += (f" La version correcte est déjà dans la base ({p['evidence'][0]['id']}) : écarter évite "
                                 "un doublon." if fr else
                                 f" The correct version is already in the base ({p['evidence'][0]['id']}): discarding "
                                 "avoids a duplicate.")
        if not p["explanation"]:
            p["explanation"] = ("Absent de la base : sera ajouté avec votre document comme source." if fr else
                                "Not in the knowledge base: it will be added with your document as its source.")
    return {"document": filename, "language": lang, "proposals": proposals, "skipped_out_of_range": skipped,
            "mode": mode, "warnings": warnings}


def _correction_from(event, fr: bool) -> dict[str, Any]:  # noqa: ANN001
    return {"title": (event.title_fr if fr and event.title_fr else event.title), "date": event.start_date.isoformat(),
            "date_precision": event.date_precision, "status": event.status.value, "category": event.category.value}


def _deterministic_check(ctx: SimpleNamespace, p: dict[str, Any], fr: bool) -> None:
    sentence = p["quote"] if YEAR_RE.search(p["quote"] or "") else f"{p['title']} ({p['year']})."
    snap = DocSnapshot(id="import", name="import", title="", content=sentence, version_id="", structure=[],
                       entities={}, injection_flags=[], language="fr" if fr else "en")
    for issue in kb_cross_check(ctx, snap):
        event = ctx.kb.by_id.get(issue["evidence"][0]["id"])
        if event is None:
            continue
        p["evidence"] = [event.citation()]
        if issue["status"] == "verified_kb":
            p["verdict"] = "already_in_kb"
            p["explanation"] = (f"Déjà dans la base ({event.id})." if fr else f"Already in the knowledge base ({event.id}).")
        elif issue["status"] == "contradicted_kb":
            p["verdict"] = "incorrect"
            p["correction"] = _correction_from(event, fr)
            p["explanation"] = (f"La base date cet événement de {event.start_date.year}, pas de {p['year']}." if fr else
                                f"The knowledge base dates this event {event.start_date.year}, not {p['year']}.")
        elif issue["status"] == "unsupported":
            p["verdict"] = "future_as_fact"
            p["correction"] = {"status": event.status.value}
            p["explanation"] = ("Présenté comme réalisé, mais c'est encore un événement prévu : il sera enregistré comme tel."
                                if fr else "Told as done, but it is still a planned event: it will be recorded as such.")
        return
    if p["status"] == Status.documented_fact.value and date.fromisoformat(p["date"]) > get_settings().kb_fact_cutoff:
        p["status"] = Status.announced.value


async def _llm_check(ctx: SimpleNamespace, provider: LLMProvider, proposals: list[dict], lang: str) -> None:
    candidates: dict[str, Any] = {}
    for p in proposals:
        query = f"{p['title']} {p['description']}"
        ids = [h.id for h in ctx.index.search("kb", query, k=4)]
        for e in _strong_matches(ctx, query, candidates=ids) or [ctx.kb.by_id[i] for i in ids[:2] if i in ctx.kb.by_id]:
            candidates[e.id] = e
    payload = {
        "items": [{"pid": p["pid"], "title": p["title"], "description": p["description"], "date": p["date"][:4]
                   if p["date_precision"] == "year" else p["date"]} for p in proposals],
        "knowledge_base": [{"id": e.id, "title": e.title, "date": e.start_date.isoformat(), "status": e.status.value,
                            "description": e.description} for e in candidates.values()],
    }
    data = await _llm(
        provider,
        "Verify each item extracted from a user's document against the knowledge-base records. verdict: "
        "already_in_kb (the same event with the same date is a record: give kb_id), incorrect (a record shows a fact of "
        "the item is wrong, e.g. date, winner, place, figure: give kb_id and the corrected_* fields that fix it, in the "
        "item's language), consistent (records agree but it is not the same event), not_in_kb (nothing to compare). "
        "Use only the records given, never outside knowledge; when unsure use not_in_kb. explanation: one short "
        "sentence for the user.",
        json.dumps(payload, ensure_ascii=False), CheckLLM, lang)
    by_pid = {p["pid"]: p for p in proposals}
    for c in data.get("items", []):
        p = by_pid.get(c.get("pid"))
        event = ctx.kb.by_id.get(c.get("kb_id") or "")
        if p is None or p["verdict"] in ("incorrect", "future_as_fact"):  # keep the rule-based finding
            continue
        verdict = c.get("verdict")
        if verdict == "incorrect" and event:
            correction = {k: v for k, v in {"title": c.get("corrected_title"), "description": c.get("corrected_description")}.items() if v}
            parsed = parse_date(c.get("corrected_date") or "")
            if parsed and KB_MIN_DATE <= parsed[0] <= KB_MAX_DATE:
                correction.update({"date": parsed[0].isoformat(), "date_precision": parsed[1]})
            if correction:
                p.update(verdict="incorrect", correction=correction, evidence=[event.citation()], explanation=c["explanation"])
        elif verdict == "already_in_kb" and event:
            p.update(verdict="already_in_kb", evidence=[event.citation()], explanation=c["explanation"])
        elif verdict == "consistent" and event:
            p.update(evidence=[event.citation()], explanation=c["explanation"])


# ------------------------------------------------------------------------------------------------ accept
class AcceptedItem(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    description: str = Field(min_length=10, max_length=2000)
    date: str
    date_precision: Literal["day", "month", "year"] = "year"
    category: str
    scope: str = Field(min_length=1, max_length=120)
    status: str


def accept(document: str, items: list[AcceptedItem]) -> dict[str, Any]:
    """Validate and save the accepted proposals. Invalid ones are reported, never silently fixed."""
    kb = get_kb()
    cutoff = get_settings().kb_fact_cutoff
    created: list[KBEvent] = []
    rejected: list[dict[str, str]] = []
    for item in items:
        parsed = parse_date(item.date)
        if not parsed:
            rejected.append({"title": item.title, "reason": "invalid date"})
            continue
        start = parsed[0]
        status = item.status
        if status == Status.documented_fact.value and start > cutoff:
            rejected.append({"title": item.title, "reason": "a future event cannot be recorded as a fact"})
            continue
        try:
            event = KBEvent(
                id=kb.next_user_id(start.year, {e.id for e in created}), title=item.title, title_fr=None,
                description=item.description, category=item.category, scope=item.scope, start_date=start,
                date_precision=item.date_precision, source_name=document[:200], source_url=None, status=status,
                verification="user_reviewed", tags=["import"], last_reviewed=date.today(), origin="user_import")
        except ValidationError as exc:
            rejected.append({"title": item.title, "reason": "; ".join(e["msg"] for e in exc.errors())[:200]})
            continue
        created.append(event)
    if created:
        kb.add(created)
        save_user_events(kb)
        get_index().add("kb", [(e.id, e.search_text(), {"category": e.category.value, "status": e.status.value,
                                                        "year": e.year}) for e in created])
        log.info("Knowledge base: %d record(s) imported from a user document", len(created))
    return {"created": [{**e.model_dump(mode="json"), "is_fact": e.is_fact, "year": e.year} for e in created],
            "rejected": rejected, "total": len(kb.events)}
