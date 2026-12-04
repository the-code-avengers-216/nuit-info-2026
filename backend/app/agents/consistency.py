"""Agent 4 — Consistency & Verification.

Deterministic detectors (always run):
  * conflicting values for the same subject (dates, amounts, percentages, counts) within or across documents;
  * impossible date ranges (end before start);
  * percentage breakdowns exceeding 100 %;
  * cross-check of dated statements against the knowledge base (verified / contradicted);
  * future events (scheduled/forecast) written as if they had already happened;
  * absolute claims without support.
The LLM (when configured) adds semantic contradictions; every quote it returns must exist verbatim in the
document or the issue is discarded. Corrections are only suggested when evidence exists.
"""
from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.text import normalize_ws, split_sentences, strip_accents, tokenize
from app.database.db import session_scope
from app.database.models import Document
from app.llm.base import LLMError, TokenUsage
from app.services.changes import ProposedChange, create_changeset, current_version, serialize_changeset

from .base import Agent, AgentOutput, DocSnapshot, RunContext
from .document_analysis import detect_doc_type, find_incomplete

CHANGE_WORDS = {"hausse", "baisse", "augment", "diminu", "increa", "decrea", "grew", "rose", "fell", "drop", "contre",
                "versus", "compar", "passe", "previo", "precede", "objec", "target", "forec", "prevu", "prevision",
                "estim", "initi", "ancien", "nouvea", "revis", "until", "jusqu", "depuis", "since",
                "progre", "evolu", "variat", "moyen", "average", "chacun", "each"}
PAST_MARKERS = re.compile(
    r"\b(took place|happened|was held|were held|won|has been|had been|was launched|landed|was signed|occurred|was|were|"
    r"a été|ont été|fut|furent|a eu lieu|s'est tenue?|s'est déroulée?|ont eu lieu|a remporté|a été lancée?|a atterri|a été signée?|s'est produite?)\b",
    re.IGNORECASE,
)
ABSOLUTE_CLAIMS = re.compile(
    r"\b(always|never|guaranteed|100\s?% (?:sure|certain|safe)|the best in the world|the first ever|undeniably|"
    r"proven fact|toujours|jamais|garanti|le meilleur au monde|le premier au monde|incontestablement|sans aucun doute)\b",
    re.IGNORECASE,
)
RANGE_RE = re.compile(
    r"\b(?:from|between|du|de|entre)\s+(?P<a>(?:\d{1,2}\s+\w+\s+)?(?:19|20)\d{2})\s+(?:to|and|au|à|et|-)\s+"
    r"(?P<b>(?:\d{1,2}\s+\w+\s+)?(?:19|20)\d{2})\b|\b(?P<c>(?:19|20)\d{2})\s?[–-]\s?(?P<d>(?:19|20)\d{2})\b",
    re.IGNORECASE,
)


class LLMIssue(BaseModel):
    quote: str = Field(description="exact text copied from the document")
    other_quote: str | None = Field(default=None, description="for contradictions: the other exact passage")
    type: Literal["contradiction", "inconsistent_date", "inconsistent_figure", "unsupported_claim",
                  "missing_information", "possible_factual_error"]
    reason: str
    suggestion: str | None = Field(default=None, description="only if the correct value is certain from the text")
    severity: Literal["high", "medium", "low"] = "medium"


class LLMIssueList(BaseModel):
    issues: list[LLMIssue] = Field(default_factory=list)


QUESTION_TAG = re.compile(r"\s*,?\s*(?:non|n'est-ce pas|n’est-ce pas|right|isn't it|no)\s*\?\s*$|\s*\?\s*$", re.IGNORECASE)


def _words(text: str) -> frozenset[str]:
    return frozenset(t for t in tokenize(text) if not t.isdigit())


def _similar(a: frozenset[str], b: frozenset[str]) -> bool:
    return bool(a and b) and len(a & b) / min(len(a), len(b)) >= 0.6


class ClaimCheck(BaseModel):
    claim: str = Field(description="the statement, copied from the user's message")
    verdict: Literal["correct", "incorrect", "not_in_kb"]
    correction: str | None = Field(default=None, description="the corrected statement, only when verdict is incorrect")
    explanation: str = Field(description="one short sentence")
    source_ids: list[str] = Field(default_factory=list, description="ids of the records used, e.g. EVT-2020-4010")


class ClaimList(BaseModel):
    claims: list[ClaimCheck] = Field(default_factory=list)


def _prefixes(tokens: list[str]) -> set[str]:
    return {t[:5] for t in tokens if len(t) >= 3 and not t.isdigit()}


def collect_mentions(doc: DocSnapshot) -> list[dict[str, Any]]:
    """Numeric mentions with a context signature (word prefixes around the value + years in the sentence)."""
    sentences = split_sentences(doc.content)
    e = doc.entities or {}

    def sentence_of(pos: int):
        for s in sentences:
            if s.start <= pos < s.end:
                return s
        return None

    raw: list[tuple[str, Any, dict[str, Any]]] = []
    for d in e.get("dates", []):
        raw.append(("date", d["year"], d))
    for a in e.get("amounts", []):
        raw.append((f"amount:{a['currency']}", round(a["value"], 2), a))
    for p in e.get("percentages", []):
        raw.append(("percent", p["value"], p))
    for f in e.get("figures", []):
        raw.append((f"figure:{f['unit'][:5]}", f["value"], f))

    mentions = []
    for cls, value, m in raw:
        s = sentence_of(m["start"])
        if s is None or s.text.lstrip().startswith("#"):
            continue
        rel = m["start"] - s.start
        before = s.text[max(0, rel - 70) : rel]
        after = s.text[rel + len(m["text"]) : rel + len(m["text"]) + 35]
        ctx_tokens = tokenize(before + " " + after)
        signature = _prefixes(ctx_tokens)
        if cls != "date":
            signature |= {f"y{y}" for y in re.findall(r"\b(?:19|20)\d{2}\b", s.text)}
        mentions.append({"doc_id": doc.id, "doc_name": doc.name, "class": cls, "value": value, "text": m["text"],
                         "start": m["start"], "end": m["end"], "sentence": s.text, "s_start": s.start,
                         "signature": signature,
                         "change_context": any(t.startswith(c) for t in ctx_tokens for c in CHANGE_WORDS)})
    return mentions


def find_value_conflicts(mentions: list[dict[str, Any]], *, cross_doc_only: bool = False) -> list[dict[str, Any]]:
    issues = []
    seen: set[tuple] = set()
    for i, a in enumerate(mentions):
        for b in mentions[i + 1 :]:
            if a["class"] != b["class"] or a["value"] == b["value"]:
                continue
            if cross_doc_only and a["doc_id"] == b["doc_id"]:
                continue
            if a["doc_id"] == b["doc_id"] and a["s_start"] == b["s_start"]:
                continue  # same sentence: usually a comparison ("from 12 to 15")
            if a["change_context"] or b["change_context"]:
                continue
            shared = a["signature"] & b["signature"]
            union = a["signature"] | b["signature"]
            words = [w for w in shared if not w.startswith("y")]
            if len(words) < 2 or len(shared) / max(1, min(len(a["signature"]), len(b["signature"]))) < 0.4:
                continue
            key = (a["doc_id"], a["start"], b["doc_id"], b["start"])
            if key in seen:
                continue
            seen.add(key)
            kind = "inconsistent_date" if a["class"] == "date" else "inconsistent_figure"
            issues.append({
                "type": kind, "severity": "high", "detector": "value_conflict",
                "quote": a["sentence"], "location": {"document_id": a["doc_id"], "start": a["s_start"],
                                                    "end": a["s_start"] + len(a["sentence"]), "value_text": a["text"]},
                "related": {"quote": b["sentence"], "document_id": b["doc_id"], "document_name": b["doc_name"],
                            "start": b["s_start"], "end": b["s_start"] + len(b["sentence"]), "value_text": b["text"]},
                "reason_key": "value_conflict", "values": [a["text"], b["text"]],
                "shared_context": sorted(words)[:6], "status": "needs_review", "suggestion": None,
            })
    return issues


def find_bad_ranges(doc: DocSnapshot) -> list[dict[str, Any]]:
    issues = []
    for m in RANGE_RE.finditer(doc.content):
        a, b = (m.group("a"), m.group("b")) if m.group("a") else (m.group("c"), m.group("d"))
        ya, yb = int(re.search(r"(19|20)\d{2}", a).group(0)), int(re.search(r"(19|20)\d{2}", b).group(0))
        if yb < ya:
            issues.append({
                "type": "inconsistent_date", "severity": "high", "detector": "date_range",
                "quote": m.group(0), "location": {"document_id": doc.id, "start": m.start(), "end": m.end()},
                "reason_key": "range_reversed", "values": [a, b], "status": "needs_review", "suggestion": None,
            })
    return issues


def find_percentage_overflows(doc: DocSnapshot) -> list[dict[str, Any]]:
    issues = []
    perc = (doc.entities or {}).get("percentages", [])
    for para in re.finditer(r"[^\n]+(?:\n(?!\n)[^\n]+)*", doc.content):
        inside = [p for p in perc if para.start() <= p["start"] < para.end()]
        text = strip_accents(para.group(0).lower())
        if len(inside) >= 3 and re.search(r"repartition|breakdown|share|distribution|split|repartis|parts? de|composition", text):
            total = sum(p["value"] for p in inside)
            if total > 100.5:
                issues.append({
                    "type": "inconsistent_figure", "severity": "medium", "detector": "percent_sum",
                    "quote": para.group(0)[:400], "location": {"document_id": doc.id, "start": para.start(), "end": para.end()},
                    "reason_key": "percent_overflow", "values": [p["text"] for p in inside], "total": round(total, 1),
                    "status": "needs_review", "suggestion": None,
                })
    return issues


ABBREVIATION_TEXT = {"JO": "Jeux olympiques", "JOP": "Jeux olympiques et paralympiques", "CDM": "Coupe du monde"}
ABBREVIATIONS = re.compile(r"\b(JOP?|CDM)\b")


def _strong_matches(ctx: RunContext, text: str, k: int = 6, candidates: list[str] | None = None) -> list:
    """KB events that a sentence clearly refers to (title words or rare tags, places excluded).
    `candidates` (record ids) replaces the index search, e.g. with already year-filtered results."""
    text = ABBREVIATIONS.sub(lambda m: ABBREVIATION_TEXT[m.group(1).upper()], text)
    sent_prefixes = {t[:5] for t in tokenize(text)}
    raw_lower = strip_accents(text.lower())
    distinctive = _distinctive_tags(ctx)
    out = []
    ids = candidates if candidates is not None else [hit.id for hit in ctx.index.search("kb", text, k=k)]
    for event_id in ids:
        event = ctx.kb.by_id.get(event_id)
        if event is None:
            continue
        places = _place_words(event)
        title_tokens = [t for t in tokenize(event.title + " " + (event.title_fr or ""))
                        if len(t) >= 4 and not t.isdigit() and t not in places]
        title_prefixes = {t[:5] for t in title_tokens}
        overlap = title_prefixes & sent_prefixes
        anchors = [tag for tag in event.tags if tag in distinctive
                   and re.search(rf"\b{re.escape(strip_accents(tag.lower()))}\b", raw_lower)]
        if len(overlap) >= 2 or (anchors and len(overlap) >= 1):
            out.append((len(overlap) / max(1, len(title_prefixes)) + 0.15 * len(anchors), event))
    # Strongest textual match first (stable for ties, i.e. retrieval order).
    return [e for _, e in sorted(out, key=lambda x: -x[0])]


def _series_key(event) -> set[str]:  # noqa: ANN001
    places = _place_words(event)
    return {t[:5] for t in tokenize(event.title + " " + (event.title_fr or ""))
            if len(t) >= 4 and not t.isdigit() and t not in places}


def _series_sibling(ctx: RunContext, event, years: list[int]):  # noqa: ANN001
    """Another edition of the same recurring event held in one of `years` (similar title, different year)."""
    key = _series_key(event)
    for other in ctx.kb.by_id.values():
        if other.id != event.id and other.start_date.year in years:
            shared = key & _series_key(other)
            if len(shared) >= 2 and len(shared) >= 0.4 * min(len(key), len(_series_key(other)) or 1):
                return other
    return None


def kb_cross_check(ctx: RunContext, doc: DocSnapshot) -> list[dict[str, Any]]:
    issues = []
    for s in split_sentences(doc.content):
        if s.text.lstrip().startswith("#"):
            continue
        years = [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", s.text)]
        if not years:
            continue
        matches = _strong_matches(ctx, s.text)
        if not matches:
            continue
        loc = {"document_id": doc.id, "start": s.start, "end": s.end}
        future = [e for e in matches if not e.is_fact]
        facts = [e for e in matches if e.is_fact]
        if future and PAST_MARKERS.search(s.text) and (not facts or future[0] is matches[0]):
            event = future[0]
            issues.append({
                "type": "possible_factual_error", "severity": "high", "detector": "kb_status", "quote": s.text,
                "location": loc, "reason_key": "future_as_fact", "kb_status": event.status.value,
                "evidence": [event.citation()], "status": "unsupported", "suggestion": None,
            })
            continue
        if not facts:
            continue
        agreeing = [e for e in facts[:2]  # the closest matches only: a loosely related record of that year proves nothing
                    if set(range(e.start_date.year, (e.end_date or e.start_date).year + 1)) & set(years)]
        if not agreeing and _series_sibling(ctx, facts[0], years):
            continue  # a recurring event (World Cup 2018 / 2022): the year is not the error, nothing certain to say
        if agreeing:
            issues.append({
                "type": "verified", "severity": "info", "detector": "kb_check", "quote": s.text, "location": loc,
                "reason_key": "kb_verified", "evidence": [agreeing[0].citation()], "status": "verified_kb",
                "suggestion": None,
            })
        elif len(set(years)) == 1:
            event, year = facts[0], years[0]
            m = re.search(rf"\b{year}\b", s.text)
            abs_start = s.start + m.start()
            issues.append({
                "type": "possible_factual_error", "severity": "high", "detector": "kb_check", "quote": s.text,
                "location": {**loc, "value_start": abs_start, "value_end": abs_start + 4},
                "reason_key": "kb_contradiction", "values": [str(year), str(event.start_date.year)],
                "evidence": [event.citation()], "status": "contradicted_kb", "suggestion": str(event.start_date.year),
            })
    return issues


_DISTINCTIVE: dict[int, set[str]] = {}


def _place_words(event) -> set[str]:  # noqa: ANN001
    return set(tokenize(event.scope)) | {"world", "global", "monde", "europ", "afric", "asia", "unit", "state", "nation"}


def _distinctive_tags(ctx: RunContext) -> set[str]:
    """Tags rare enough in the knowledge base to identify an event (e.g. 'brexit', 'chatgpt'), excluding places."""
    key = id(ctx.kb)
    if key not in _DISTINCTIVE:
        from collections import Counter

        counts = Counter(t for e in ctx.kb.events for t in set(e.tags))
        scopes = {strip_accents(w) for e in ctx.kb.events for w in e.scope.lower().replace(",", " ").split()}
        _DISTINCTIVE[key] = {t for t, c in counts.items() if c <= 3 and len(t) >= 5 and strip_accents(t) not in scopes}
    return _DISTINCTIVE[key]


def find_absolute_claims(doc: DocSnapshot) -> list[dict[str, Any]]:
    issues = []
    for s in split_sentences(doc.content):
        if ABSOLUTE_CLAIMS.search(s.text) and not re.search(r"\[[KD]:|source|selon|according to|\(\d{4}\)", s.text, re.I):
            issues.append({
                "type": "unsupported_claim", "severity": "low", "detector": "absolute_claim", "quote": s.text,
                "location": {"document_id": doc.id, "start": s.start, "end": s.end}, "reason_key": "absolute_claim",
                "status": "unsupported", "suggestion": None,
            })
    return issues[:8]


REASONS = {
    "fr": {
        "value_conflict": "Deux passages donnent des valeurs différentes ({values}) pour ce qui semble être la même information "
                          "(contexte commun : {ctx}). Une seule peut être correcte : vérifiez la source.",
        "range_reversed": "La date de fin ({b}) est antérieure à la date de début ({a}).",
        "percent_overflow": "Les pourcentages de cette répartition totalisent {total} %, soit plus de 100 %.",
        "kb_verified": "Date cohérente avec la base de connaissances.",
        "kb_contradiction": "La base de connaissances date cet événement de {kb} (source : {src}), le document indique {doc}.",
        "kb_unclear": "L'événement est connu de la base de connaissances mais la date du document ne peut pas être vérifiée.",
        "future_as_fact": "Cet événement est seulement « {status} » dans la base de connaissances : il ne peut pas être présenté comme un fait accompli.",
        "absolute_claim": "Affirmation absolue sans source : à étayer ou nuancer.",
    },
    "en": {
        "value_conflict": "Two passages give different values ({values}) for what appears to be the same information "
                          "(shared context: {ctx}). Only one can be right: check the source.",
        "range_reversed": "The end date ({b}) is earlier than the start date ({a}).",
        "percent_overflow": "The percentages in this breakdown add up to {total}%, which exceeds 100%.",
        "kb_verified": "Date consistent with the knowledge base.",
        "kb_contradiction": "The knowledge base dates this event to {kb} (source: {src}); the document says {doc}.",
        "kb_unclear": "The event is in the knowledge base but the document's date could not be verified.",
        "future_as_fact": "This event is only '{status}' in the knowledge base: it cannot be presented as something that already happened.",
        "absolute_claim": "Absolute claim without a source: support it or soften it.",
    },
}


def explain(issue: dict[str, Any], lang: str) -> str:
    t = REASONS["fr" if lang == "fr" else "en"]
    key = issue.get("reason_key")
    vals = issue.get("values", [])
    ev = (issue.get("evidence") or [{}])[0]
    if key == "value_conflict":
        return t[key].format(values=" ≠ ".join(vals), ctx=", ".join(issue.get("shared_context", [])))
    if key == "range_reversed":
        return t[key].format(a=vals[0], b=vals[1])
    if key == "percent_overflow":
        return t[key].format(total=issue.get("total"))
    if key == "kb_contradiction":
        return t[key].format(kb=ev.get("date"), src=ev.get("source_name") or ev.get("id"), doc=vals[0] if vals else "?")
    if key == "future_as_fact":
        return t[key].format(status=issue.get("kb_status", "").replace("_", " "))
    return t.get(key, issue.get("reason", ""))


def quote_in(doc: DocSnapshot, quote: str) -> tuple[int, int] | None:
    if not quote or len(quote) < 6:
        return None
    pos = doc.content.find(quote)
    if pos >= 0:
        return pos, pos + len(quote)
    # Whitespace/case-insensitive match, mapped back to offsets.
    norm_quote = normalize_ws(quote).lower()
    pattern = r"\s+".join(re.escape(w) for w in norm_quote.split(" "))
    m = re.search(pattern, doc.content, re.IGNORECASE)
    return (m.start(), m.end()) if m else None


class ConsistencyAgent(Agent):
    key = "consistency"
    name = "Consistency & Verification"
    role = "Detects contradictions, inconsistent dates/figures and missing information; verifies against the knowledge base."

    async def run(self, ctx: RunContext, task: str) -> AgentOutput:
        if task == "missing":
            return await self._missing(ctx)
        if task == "claims":
            return await self._claims(ctx)
        usage = TokenUsage()
        warnings: list[str] = []
        lang = ctx.language
        issues: list[dict[str, Any]] = []
        mentions_by_doc = {d.id: collect_mentions(d) for d in ctx.documents}
        compare = task == "compare" and len(ctx.documents) >= 2
        if compare:
            all_mentions = [m for ms in mentions_by_doc.values() for m in ms]
            issues += find_value_conflicts(all_mentions, cross_doc_only=True)
        for doc in ctx.documents:
            issues += find_value_conflicts(mentions_by_doc[doc.id])
            issues += find_bad_ranges(doc)
            issues += find_percentage_overflows(doc)
            issues += kb_cross_check(ctx, doc)
            issues += find_absolute_claims(doc)

        mode = "deterministic"
        discarded = 0
        if ctx.use_llm and ctx.documents:
            try:
                llm_issues, discarded = await self._llm_issues(ctx, usage, compare)
                issues += llm_issues
                mode = "llm+deterministic"
            except LLMError as exc:
                warnings.append(self.fallback_warning(exc))
                mode = "heuristic_fallback"
        if discarded:
            warnings.append(f"{discarded} model finding(s) discarded because their quote was not found in the document.")

        for i, issue in enumerate(issues):
            issue["id"] = f"I{i + 1}"
            issue.setdefault("reason", explain(issue, lang))
            if issue.get("location", {}).get("document_id"):
                d = ctx.doc(issue["location"]["document_id"])
                issue["location"]["document_name"] = d.name if d else ""

        changesets = self._factual_changeset(ctx, issues)
        problems = [i for i in issues if i["status"] != "verified_kb"]
        verified = [i for i in issues if i["status"] == "verified_kb"]
        summary = (f"{len(problems)} issue(s) to review"
                   + (f", {len(verified)} statement(s) verified against the knowledge base" if verified else "")
                   + (f"; {sum(c['total'] for c in changesets)} factual correction(s) proposed" if changesets else "") + ".")
        return AgentOutput(summary=summary, data={"issues": issues, "changesets": changesets, "compare": compare},
                           mode=mode, needs_review=bool(problems), warnings=warnings, usage=usage)

    # ------------------------------------------------------------------ the user's own statements
    async def _claims(self, ctx: RunContext) -> AgentOutput:
        """Checks the factual statements of the chat message against the knowledge base and proposes corrections."""
        usage = TokenUsage()
        warnings: list[str] = []
        fr = ctx.language == "fr"
        # "X won in 2022 and Y in 2028 was a success" holds two claims: check each dated clause on its own.
        clauses = re.sub(r"\s*(?:;|,?\s+(?:et|and|mais|but|puis|then)\s+)(?=[^.;]*\b(?:19|20)\d{2}\b)", ".\n\n", ctx.request)
        message = DocSnapshot(id="message", name="message", title="", content=clauses, version_id="", structure=[],
                              entities={}, injection_flags=[], language=ctx.language)
        deterministic = []
        for issue in kb_cross_check(ctx, message):
            if issue["status"] == "verified_kb" and ctx.use_llm:
                continue
            ev = (issue.get("evidence") or [{}])[0]
            if issue["status"] == "contradicted_kb":
                loc = issue["location"]
                a, b = loc["value_start"] - loc["start"], loc["value_end"] - loc["start"]
                issue["suggestion"] = issue["quote"][:a] + issue["suggestion"] + issue["quote"][b:]
                issue["reason"] = (f"D'après la base de connaissances, cela date de {ev.get('date', '')[:4]} "
                                   f"(source : {ev.get('source_name') or ev.get('id')})." if fr else
                                   f"According to the knowledge base this happened in {ev.get('date', '')[:4]} "
                                   f"(source: {ev.get('source_name') or ev.get('id')}).")
            elif issue["status"] == "verified_kb":
                issue["reason"] = ("La date correspond à la base de connaissances (seule la date est contrôlée sans LLM)." if fr
                                   else "The date matches the knowledge base (only the date is checked without an LLM).")
            issue.pop("location", None)
            deterministic.append(issue)

        issues, mode = deterministic, "deterministic"
        # The year written in a wrong statement must not hide the record that contradicts it ("COVID pandemic in 2019"):
        # add matches searched without the year filter, plus the records found by the date check.
        from .knowledge import parse_query_filters, search_events

        events = list((ctx.results.get("knowledge.retrieve") or {}).get("events", [])[:10])
        no_year = {k: v for k, v in parse_query_filters(ctx.request).items() if not k.startswith("year")}
        seen = {e["id"] for e in events}
        evidence_ids = [ev["id"] for i in deterministic for ev in i.get("evidence") or []]
        extra = [e for e in search_events(ctx, ctx.request, k=6, filters=no_year) if e["id"] not in seen]
        extra += [e for e in search_events(ctx, " ".join(ctx.kb.by_id[i].title for i in evidence_ids if i in ctx.kb.by_id), k=4,
                                           filters={}) if e["id"] in evidence_ids] if evidence_ids else []
        for e in extra:
            if e["id"] not in seen:
                events.append(e)
                seen.add(e["id"])
        if ctx.use_llm and events:
            try:
                records = json.dumps([{"id": e["id"], "date": e["date"], "title": e["title"], "description": e["description"],
                                       "status": e["status"]} for e in events], ensure_ascii=False)
                data = await self.ask_llm(
                    ctx,
                    instructions=(
                        "You fact-check the statements made in the user's chat message against knowledge-base records. "
                        "List only factual statements (not questions, opinions or instructions). For each: verdict "
                        "'correct' if the records confirm it, 'incorrect' if a record contradicts it (wrong date, winner, "
                        "place, figure, or a future/scheduled event presented as already done), 'not_in_kb' if no record "
                        "covers it. For 'incorrect', give the correct information in `correction`, phrased as the "
                        "corrected statement. Use only the records given; never use outside knowledge. Return an empty "
                        "list when the message contains no factual statement."),
                    content=f"USER MESSAGE:\n<<<\n{ctx.request}\n>>>\n\nKNOWLEDGE-BASE RECORDS (JSON):\n{records}",
                    schema=ClaimList, usage=usage, max_tokens=1500,
                )
                llm_issues = []
                for c in data.get("claims", []):
                    ids = [i.removeprefix("K:") for i in c.get("source_ids", [])]
                    evidence = [ctx.kb.by_id[i].citation() for i in ids if i in ctx.kb.by_id]
                    status = {"correct": "verified_kb", "incorrect": "contradicted_kb", "not_in_kb": "insufficient_info"}[c["verdict"]]
                    if status != "insufficient_info" and not evidence:
                        status = "needs_review"  # a verdict without a record behind it is not shown as verified/contradicted
                    llm_issues.append({
                        "type": "possible_factual_error" if status == "contradicted_kb" else "statement",
                        "severity": "high" if status == "contradicted_kb" else "info", "detector": "llm",
                        "quote": c["claim"], "reason": c["explanation"], "status": status, "evidence": evidence,
                        "suggestion": c.get("correction") if status == "contradicted_kb" else None,
                    })
                # Keep what the model missed: a future event told as done (always), and date contradictions
                # (when it found none), each replacing its vaguer verdict on the same statement.
                firm = {_words(i["quote"]) for i in llm_issues if i["status"] == "contradicted_kb"}
                found = [i for i in deterministic if i.get("reason_key") == "future_as_fact"
                         and not any(_similar(_words(i["quote"]), w) for w in firm)]
                if not firm:
                    found += [i for i in deterministic if i["status"] == "contradicted_kb"]
                covered = {_words(i["quote"]) for i in found}
                llm_issues = [i for i in llm_issues if not (i["status"] in ("insufficient_info", "needs_review", "verified_kb")
                                                            and any(_similar(_words(i["quote"]), w) for w in covered))]
                llm_issues += found
                issues = llm_issues
                mode = "llm+deterministic"
            except LLMError as exc:
                warnings.append(self.fallback_warning(exc))
                mode = "heuristic_fallback"

        for i, issue in enumerate(issues):
            issue["id"] = f"C{i + 1}"
            issue.setdefault("reason", explain(issue, ctx.language))
            if issue.get("suggestion"):  # "…, non ?" is part of the question, not of the corrected fact
                issue["suggestion"] = QUESTION_TAG.sub(".", issue["suggestion"].strip())
        wrong = sum(1 for i in issues if i["status"] == "contradicted_kb")
        used_ids = {ev["id"] for i in issues for ev in i.get("evidence") or []}
        return AgentOutput(summary=f"{len(issues)} statement(s) checked in the message, {wrong} contradicted by the knowledge base.",
                           data={"issues": issues, "claims": True, "changesets": [],
                                 "events": [e for e in events if e["id"] in used_ids]},
                           mode=mode, warnings=warnings, usage=usage)

    async def _llm_issues(self, ctx: RunContext, usage: TokenUsage, compare: bool) -> tuple[list[dict[str, Any]], int]:
        docs_text = "\n\n".join(self.doc_block(ctx, d, ctx.max_context_chars // max(1, len(ctx.documents)))
                                for d in ctx.documents)
        kb_context = ctx.results.get("knowledge.retrieve", {}).get("events", [])[:10]
        kb_lines = "\n".join(f"[K:{e['id']}] {e['date']} — {e['title']} (status: {e['status']})" for e in kb_context)
        data = await self.ask_llm(
            ctx,
            instructions=(
                "You verify documents. Find contradictions between passages"
                + (" and between the documents" if compare else "")
                + ", inconsistent dates or figures, unsupported claims and missing information. Quote passages "
                "EXACTLY as written. Suggest a correction only when the correct value is certain from the documents "
                "or the reference facts; otherwise leave suggestion null. Do not report style issues."
            ),
            content=f"User request: {ctx.request}\n\nReference facts (knowledge base):\n{kb_lines or '(none)'}\n\n{docs_text}",
            schema=LLMIssueList, usage=usage, max_tokens=4000,
        )
        out, discarded = [], 0
        for item in data["issues"][:20]:
            located = None
            for d in ctx.documents:
                span = quote_in(d, item["quote"])
                if span:
                    located = (d, span)
                    break
            if not located:
                discarded += 1
                continue
            d, (start, end) = located
            issue = {
                "type": item["type"], "severity": item["severity"], "detector": "llm", "quote": d.content[start:end],
                "location": {"document_id": d.id, "start": start, "end": end}, "reason": item["reason"],
                "status": "needs_review" if item["type"] != "unsupported_claim" else "unsupported",
                "suggestion": item.get("suggestion"),
            }
            if item.get("other_quote"):
                for d2 in ctx.documents:
                    span2 = quote_in(d2, item["other_quote"])
                    if span2:
                        issue["related"] = {"quote": d2.content[span2[0]:span2[1]], "document_id": d2.id,
                                            "document_name": d2.name, "start": span2[0], "end": span2[1]}
                        break
            if any(abs(o["location"]["start"] - start) < 5 and o["location"]["document_id"] == d.id for o in out):
                continue
            out.append(issue)
        return out, discarded

    def _factual_changeset(self, ctx: RunContext, issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
        changesets = []
        for doc in ctx.documents:
            proposals = []
            for issue in issues:
                loc = issue.get("location", {})
                if (issue["status"] == "contradicted_kb" and issue.get("suggestion") and loc.get("document_id") == doc.id
                        and "value_start" in loc):
                    proposals.append(ProposedChange(
                        kind="factual", start=loc["value_start"], end=loc["value_end"],
                        original_text=doc.content[loc["value_start"]:loc["value_end"]], suggested_text=issue["suggestion"],
                        explanation=issue["reason"], sources=issue.get("evidence", []),
                        verification_status="contradicted_kb",
                    ))
            if not proposals:
                continue
            with session_scope() as db:
                document = db.get(Document, doc.id)
                cs = create_changeset(db, document=document, base=current_version(db, document), agent=self.key,
                                      title="Corrections factuelles" if ctx.language == "fr" else "Factual corrections",
                                      mode="deterministic", changes=proposals, run_id=ctx.run_id)
                if cs:
                    full = serialize_changeset(cs)
                    changesets.append({k: v for k, v in full.items() if k != "changes"}
                                      | {"document_name": doc.name, "preview": full["changes"][:5]})
        return changesets

    # ------------------------------------------------------------------ missing information
    async def _missing(self, ctx: RunContext) -> AgentOutput:
        lang = ctx.language
        analysis = {a["document_id"]: a for a in ctx.results.get("analysis.analyze", {}).get("documents", [])}
        issues, changesets = [], []
        for doc in ctx.documents:
            doc_type = analysis.get(doc.id, {}).get("document_type") or detect_doc_type(doc)
            items = analysis.get(doc.id, {}).get("incomplete") or find_incomplete(doc, doc_type)
            proposals = []
            for item in items:
                issues.append({
                    "type": "missing_information", "severity": "medium" if item["type"] != "llm_observation" else "low",
                    "detector": item["type"], "quote": item.get("text") or item.get("section") or "",
                    "location": {"document_id": doc.id, "document_name": doc.name, "start": item.get("start"),
                                 "end": item.get("end")},
                    "reason": item["detail"], "status": "insufficient_info", "suggestion": None,
                })
                if item["type"] == "missing_section":
                    heading = _section_title(item["section"], lang)
                    placeholder = ("_[À compléter : informations non présentes dans le document]_" if lang == "fr"
                                   else "_[To be completed: information not present in the document]_")
                    end = len(doc.content.rstrip("\n"))
                    proposals.append(ProposedChange(
                        kind="missing_info", start=end, end=end, original_text="",
                        suggested_text=f"\n\n## {heading}\n\n{placeholder}",
                        explanation=(f"Section « {heading} » attendue pour ce type de document ({doc_type})." if lang == "fr"
                                     else f"Section '{heading}' is expected for this type of document ({doc_type})."),
                    ))
            if proposals:
                with session_scope() as db:
                    document = db.get(Document, doc.id)
                    cs = create_changeset(db, document=document, base=current_version(db, document), agent=self.key,
                                          title="Sections manquantes" if lang == "fr" else "Missing sections",
                                          mode="deterministic", changes=proposals, run_id=ctx.run_id)
                    if cs:
                        full = serialize_changeset(cs)
                        changesets.append({k: v for k, v in full.items() if k != "changes"}
                                          | {"document_name": doc.name, "preview": full["changes"][:5]})
        for i, issue in enumerate(issues):
            issue["id"] = f"M{i + 1}"
        return AgentOutput(
            summary=f"{len(issues)} gap(s) found; {sum(c['total'] for c in changesets)} section placeholder(s) proposed.",
            data={"issues": issues, "changesets": changesets}, mode="deterministic",
            needs_review=bool(changesets),
        )


def _section_title(key: str, lang: str) -> str:
    fr = {"summary": "Synthèse", "introduction": "Introduction", "conclusion": "Conclusion",
          "recommendations": "Recommandations", "objectives": "Objectifs", "budget": "Budget",
          "timeline": "Calendrier", "risks": "Risques", "team": "Équipe et responsabilités",
          "participants": "Participants", "decisions": "Décisions", "actions": "Actions et prochaines étapes"}
    en = {"summary": "Executive summary", "introduction": "Introduction", "conclusion": "Conclusion",
          "recommendations": "Recommendations", "objectives": "Objectives", "budget": "Budget",
          "timeline": "Timeline", "risks": "Risks", "team": "Team and responsibilities",
          "participants": "Participants", "decisions": "Decisions", "actions": "Actions and next steps"}
    return (fr if lang == "fr" else en).get(key, key.title())
