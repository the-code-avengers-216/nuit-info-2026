"""Agent 3 — Writing & Correction.

* Prompt check: proposes an improved version of the user's own request (never applied silently).
* Document correction: span-anchored grammar/spelling/style proposals stored as a ChangeSet for human review.
* Rewrite/simplify a section (LLM only — no fake rewriting in demo mode).
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.text import WORD_RE, detect_language, split_sentences, strip_accents
from app.database.db import session_scope
from app.database.models import Document
from app.llm.base import LLMError, TokenUsage
from app.llm.prompts import system_prompt
from app.services.changes import ProposedChange, create_changeset, current_version, serialize_changeset, word_diff

from .base import Agent, AgentOutput, RunContext
from .period_style import (era, is_period_request, parse_period_request, question_year, rule_rewrite,
                           rule_style_question, rule_style_text, style_for, year_context)

# --------------------------------------------------------------------------- shared lexical resources
PROPER_NOUNS = {
    # EN
    "tunisia": "Tunisia", "france": "France", "morocco": "Morocco", "algeria": "Algeria", "egypt": "Egypt",
    "libya": "Libya", "europe": "Europe", "africa": "Africa", "asia": "Asia", "germany": "Germany", "spain": "Spain",
    "italy": "Italy", "china": "China", "india": "India", "japan": "Japan", "brazil": "Brazil", "canada": "Canada",
    "russia": "Russia", "ukraine": "Ukraine", "united states": "United States", "united kingdom": "United Kingdom",
    "european union": "European Union", "paris": "Paris", "tunis": "Tunis", "london": "London", "english": "English",
    "french": "French", "arabic": "Arabic", "monday": "Monday", "friday": "Friday",
    "january": "January", "february": "February", "march": "March", "april": "April", "june": "June", "july": "July",
    "august": "August", "september": "September", "october": "October", "november": "November", "december": "December",
    # FR
    "tunisie": "Tunisie", "maroc": "Maroc", "algérie": "Algérie", "algerie": "Algérie", "egypte": "Égypte",
    "libye": "Libye", "afrique": "Afrique", "allemagne": "Allemagne", "espagne": "Espagne", "italie": "Italie",
    "chine": "Chine", "inde": "Inde", "japon": "Japon", "états-unis": "États-Unis", "etats-unis": "États-Unis",
    "union européenne": "Union européenne", "royaume-uni": "Royaume-Uni",
}

EN_FIXES: list[tuple[str, str, str]] = [
    (r"\b(several|many|a few|few|various|two|three) informations\b", r"\1 pieces of information",
     "'information' is uncountable: count it with 'pieces of'"),
    (r"\binformations\b", "information", "'information' is uncountable in English"),
    (r"\badvices\b", "advice", "'advice' is uncountable in English"),
    (r"\bequipments\b", "equipment", "'equipment' is uncountable in English"),
    (r"\bdatas\b", "data", "'data' has no plural -s"),
    (r"\bfeedbacks\b", "feedback", "'feedback' is uncountable"),
    (r"\bresearches\b", "research", "'research' is usually uncountable"),
    (r"\balot\b", "a lot", "spelling: 'a lot' is two words"),
    (r"\brecieve\b", "receive", "spelling"), (r"\bwich\b", "which", "spelling"), (r"\bteh\b", "the", "spelling"),
    (r"\bbeetween\b", "between", "spelling"), (r"\bgoverment\b", "government", "spelling"),
    (r"\bdefinately\b", "definitely", "spelling"), (r"\bseperate\b", "separate", "spelling"),
    (r"\boccured\b", "occurred", "spelling"), (r"\buntill\b", "until", "spelling"),
    (r"\b(\w+) \1\b", r"\1", "repeated word"),
    (r"\b(he|she|it|the company|the team|the project|the report|this|that) (have)\b", r"\1 has",
     "subject–verb agreement (third person singular)"),
    (r"\b(he|she|it|the company|the team|the project|the report) (don't)\b", r"\1 doesn't", "subject–verb agreement"),
    (r"\b(they|we|you) (was)\b", r"\1 were", "subject–verb agreement"),
    (r"\b(more|less) (better|worse)\b", r"\2", "double comparative"),
    (r"\bcould of\b", "could have", "'could of' should be 'could have'"),
    (r"\bshould of\b", "should have", "'should of' should be 'should have'"),
    (r"\bi\b", "I", "the pronoun 'I' is always capitalised"),
]
FR_FIXES: list[tuple[str, str, str]] = [
    (r"\bmalgré que\b", "bien que", "'malgré que' est déconseillé à l'écrit"),
    (r"\bau jour d'aujourd'hui\b", "aujourd'hui", "pléonasme"),
    (r"\bpallier à\b", "pallier", "'pallier' est transitif direct"),
    (r"\bse rappeler de\b", "se rappeler", "'se rappeler' est transitif direct"),
    (r"\bsuite à\b", "à la suite de", "tournure administrative déconseillée"),
    (r"\bmonter en haut\b", "monter", "pléonasme"), (r"\bcomme par exemple\b", "par exemple", "pléonasme"),
    (r"\bréunir ensemble\b", "réunir", "pléonasme"), (r"\bprévoir à l'avance\b", "prévoir", "pléonasme"),
    (r"\bc est\b", "c'est", "apostrophe manquante"), (r"\bj ai\b", "j'ai", "apostrophe manquante"),
    (r"\bqu il\b", "qu'il", "apostrophe manquante"), (r"\bd un\b", "d'un", "apostrophe manquante"),
    (r"\bl entreprise\b", "l'entreprise", "apostrophe manquante"),
    (r"\bevenements?\b", None, "accent manquant"), (r"\beconomiques?\b", None, "accent manquant"),
    (r"\bresume\b", "résumé", "accent manquant"), (r"\bprobleme\b", "problème", "accent manquant"),
    (r"\btres\b", "très", "accent manquant"), (r"\bdeja\b", "déjà", "accent manquant"),
    (r"\ba propos\b", "à propos", "accent manquant"), (r"\bca\b", "ça", "accent manquant"),
    (r"\bsociete\b", "société", "accent manquant"), (r"\bannee\b", "année", "accent manquant"),
    (r"\bdonnees\b", "données", "accent manquant"), (r"\bpresident\b", "président", "accent manquant"),
    (r"\b(\w+) \1\b", r"\1", "mot répété"),
    (r"\bles information\b", "les informations", "accord du pluriel"),
    (r"\b(ils|elles) (a)\b", r"\1 ont", "accord sujet–verbe"),
    (r"\b(nous) (avons pas)\b", r"\1 n'avons pas", "négation incomplète"),
]
_ACCENT_WORDS = {"evenement": "événement", "evenements": "événements", "economique": "économique",
                 "economiques": "économiques"}

PROMPT_REWRITES_EN = [
    (r"^(i|we) (need|want|would like) (a|an) (report|summary|analysis) (about|on|of)\b",
     lambda m: f"Generate {m.group(3)} {m.group(4)} on"),
    (r"^(can|could) you (please )?", lambda m: ""),
    (r"\bwith some important information\b", lambda m: "highlighting the most important developments"),
    (r"\bsome important information\b", lambda m: "the most important information"),
    (r"\bthe economic events\b", lambda m: "the major economic events"),
]
PROMPT_REWRITES_FR = [
    (r"^(je|j') ?(veux|voudrais|souhaite|ai besoin d'?) ?(un|une) (rapport|résumé|synthèse|analyse) (sur|de|à propos de)\b",
     lambda m: f"Rédige {m.group(3)} {m.group(4)} sur"),
    (r"^(est-ce que )?(tu peux|pouvez-vous|peux-tu) (me )?", lambda m: ""),
    (r"\bavec (des|quelques) informations importantes\b", lambda m: "en mettant en avant les faits marquants"),
]


@lru_cache(maxsize=2)
def _spell(lang: str):
    try:
        from spellchecker import SpellChecker

        return SpellChecker(language="fr" if lang == "fr" else "en")
    except Exception:  # noqa: BLE001 - optional resource
        return None


def _match_case(src: str, repl: str) -> str:
    if src[:1].isupper() and repl[:1].islower():
        return repl[:1].upper() + repl[1:]
    return repl


def rule_corrections(text: str, lang: str, *, spell: bool = True, protected: set[str] | None = None,
                     limit: int = 80) -> list[ProposedChange]:
    """Deterministic correction proposals with exact offsets (used in demo mode or as LLM fallback)."""
    proposals: list[ProposedChange] = []
    taken: list[tuple[int, int]] = []
    protected = {p.lower() for p in (protected or set())}
    # Never touch markdown heading markers, URLs or code.
    skip_spans = [(m.start(), m.end()) for m in re.finditer(r"https?://\S+|`[^`]*`|\[[KD]:[^\]]+\]", text)]

    def free(a: int, b: int) -> bool:
        return not any(a < e and b > s for s, e in taken + skip_spans)

    def add(start: int, end: int, new: str, why: str, kind: str = "grammar") -> None:
        if free(start, end) and text[start:end] != new:
            proposals.append(ProposedChange(kind=kind, start=start, end=end, original_text=text[start:end],
                                            suggested_text=new, explanation=why))
            taken.append((start, end))

    rules = FR_FIXES if lang == "fr" else EN_FIXES
    for pattern, repl, why in rules:
        flags = 0 if pattern == r"\bi\b" else re.IGNORECASE
        for m in re.finditer(pattern, text, flags):
            if repl is None:
                word = m.group(0)
                fixed = _accent_fix(word)
                if not fixed:
                    continue
                new = _match_case(word, fixed)
            else:
                new = _match_case(m.group(0), m.expand(repl))
            add(m.start(), m.end(), new, why)

    # Proper nouns written in lower case.
    for low, proper in PROPER_NOUNS.items():
        for m in re.finditer(rf"(?<![\w/@.-]){re.escape(low)}(?![\w-])", text):
            if m.group(0) != proper and m.group(0).islower():
                add(m.start(), m.end(), proper, "proper noun should be capitalised" if lang == "en" else "majuscule au nom propre")

    # Typography.
    for m in re.finditer(r"(?<=\S) {2,}(?=\S)", text):
        add(m.start(), m.end(), " ", "double space" if lang == "en" else "double espace", "style")
    if lang == "en":
        for m in re.finditer(r"(?<=\w) +([,.;:!?])(?=\s|$)", text):
            add(m.start(), m.end(), m.group(1), "no space before punctuation in English", "style")

    # Sentence start capitalisation.
    for s in split_sentences(text):
        first = s.text[:1]
        if first.isalpha() and first.islower() and not s.text.startswith(("http", "e.g", "i.e")):
            prev = text[max(0, s.start - 3) : s.start]
            if re.search(r"[.!?]\s*$", prev) or s.start == 0 or "\n" in prev:
                add(s.start, s.start + 1, first.upper(), "sentence should start with a capital letter"
                    if lang == "en" else "majuscule en début de phrase")

    # Spelling (dictionary-based, conservative).
    checker = _spell(lang) if spell else None
    if checker is not None:
        for m in WORD_RE.finditer(text):
            if len(proposals) >= limit:
                break
            word = m.group(0)
            if (len(word) < 5 or not word.isalpha() or not word.islower() or word in protected
                    or not free(m.start(), m.end())):
                continue
            if word in checker:
                continue
            candidate = checker.correction(word)
            if candidate and candidate != word and _edit_distance(word, candidate) == 1:
                add(m.start(), m.end(), candidate, f"possible spelling mistake ('{word}' → '{candidate}')"
                    if lang == "en" else f"faute d'orthographe probable ('{word}' → '{candidate}')")
    proposals.sort(key=lambda p: p.start)
    return proposals[:limit]


def _accent_fix(word: str) -> str | None:
    return _ACCENT_WORDS.get(word.lower())


def _edit_distance(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 1:
        return 2
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def apply_proposals(text: str, proposals: list[ProposedChange]) -> str:
    out, cursor = [], 0
    for p in sorted(proposals, key=lambda x: x.start):
        if p.start < cursor:
            continue
        out.append(text[cursor : p.start])
        out.append(p.suggested_text)
        cursor = p.end
    out.append(text[cursor:])
    return "".join(out)


# --------------------------------------------------------------------------- LLM schemas
class PromptCheckLLM(BaseModel):
    needs_correction: bool
    suggestion: str = Field(description="improved prompt; identical to the original when no change is needed")
    explanation: str = Field(description="one or two sentences explaining what was improved")
    issues: list[str] = Field(default_factory=list)


class CorrectionItem(BaseModel):
    paragraph: int
    original: str = Field(description="exact substring copied from the paragraph")
    suggestion: str
    kind: Literal["grammar", "spelling", "style", "clarity"] = "grammar"
    explanation: str


class CorrectionList(BaseModel):
    corrections: list[CorrectionItem] = Field(default_factory=list)


class PeriodWord(BaseModel):
    original: str
    period: str
    why: str = ""


class PeriodLLM(BaseModel):
    rewritten: str = Field(description="the full rewritten text")
    vocabulary: list[PeriodWord] = Field(default_factory=list)
    note: str = Field(default="", description="one sentence on the style of that year")


class RewriteLLM(BaseModel):
    rewritten: str = Field(description="the rewritten section body, Markdown allowed, no heading line")
    explanation: str


class YearLexiconLLM(BaseModel):
    suggestion: str = Field(description="the user's message rewritten with the lexicon and register of the year")
    vocabulary: list[PeriodWord] = Field(default_factory=list)
    explanation: str = Field(description="one sentence on how people wrote in that year")


async def check_prompt(text: str, llm, language: str | None = None) -> dict[str, Any]:
    """Writing agent, prompt mode: proposes the message in the lexicon and register of the year it is about
    (formal for the past, light with emoji for the imagined future). Never replaces: the user decides."""
    lang = language or detect_language(text)
    usage = TokenUsage()
    original = text.strip()
    warnings: list[str] = []
    year = question_year(original)
    style = style_for(year, lang) if year and not is_period_request(original) else None
    if not style:  # no year (or today's): nothing to propose
        return _prompt_payload(original, original, "", [], "deterministic", lang, usage, warnings)
    fr = lang == "fr"
    _, vocabulary = rule_rewrite(original, year, lang)
    suggestion = rule_style_question(original, year, lang)
    explanation = (f"{style['label']} — en {year} : {style['description'][0].lower() + style['description'][1:]}" if fr
                   else f"{style['label']} — in {year}: {style['description'][0].lower() + style['description'][1:]}")
    mode = "heuristic"
    if not llm.is_mock:
        horizon = (f"Use only words, products and expressions that existed in {year}; replace newer terms with what "
                   "people said then." if style["key"] == "formal" else
                   f"{year} is in the future: imagine a plausible way of talking then, without inventing facts.")
        try:
            result = await llm.complete(
                [
                    {"role": "system", "content": system_prompt(
                        f"Rewrite the user's message as it would be written in {year}, in {style['guide']}. {horizon} "
                        "Keep exactly the same meaning, question, entities, dates and language, so that it can still "
                        "be answered. Do not answer it. vocabulary: the main wording changes (original, period wording, "
                        f"short why). explanation: one sentence on how people wrote in {year}.", lang)},
                    {"role": "user", "content": f"Message:\n<<<\n{original}\n>>>"},
                ],
                schema=YearLexiconLLM, temperature=0.5, max_tokens=900,
            )
            usage.add(result.usage)
            data = result.data or {}
            suggestion = (data.get("suggestion") or suggestion).strip()
            vocabulary = [v for v in data.get("vocabulary", []) if v.get("original") and v.get("period")][:8]
            explanation = data.get("explanation") or explanation
            mode = "llm"
        except LLMError as exc:
            warnings.append(Agent.fallback_warning(exc))
            mode = "heuristic_fallback"
    payload = _prompt_payload(original, suggestion, explanation, [f"{v['original']} → {v['period']}" for v in vocabulary],
                              mode, lang, usage, warnings)
    payload.update({"year": year, "era": era(year), "vocabulary": vocabulary,
                    "style": {k: v for k, v in style.items() if k != "guide"}})
    return payload


async def check_prompt_grammar(text: str, llm, language: str | None = None) -> dict[str, Any]:
    """Previous prompt mode (spelling, grammar, clarity). Kept for reference; the chat now uses `check_prompt`."""
    lang = language or detect_language(text)
    usage = TokenUsage()
    original = text.strip()
    warnings: list[str] = []
    if not llm.is_mock:
        try:
            result = await llm.complete(
                [
                    {"role": "system", "content": system_prompt(
                        "You improve the user's request before it is executed. Fix spelling, grammar and clarity, and "
                        "make the request precise and actionable. PRESERVE the user's intent, scope, entities, dates "
                        "and language. Do not add new requirements beyond reasonable clarification. If the request is "
                        "already clear and correct, set needs_correction=false and return it unchanged.", lang)},
                    {"role": "user", "content": f"User request to improve:\n<<<\n{original}\n>>>"},
                ],
                schema=PromptCheckLLM, temperature=0.2, max_tokens=600,
            )
            usage.add(result.usage)
            data = result.data or {}
            suggestion = (data.get("suggestion") or original).strip()
            needs = bool(data.get("needs_correction")) and suggestion != original
            return _prompt_payload(original, suggestion if needs else original, data.get("explanation", ""),
                                   data.get("issues", []), "llm", lang, usage, warnings)
        except LLMError as exc:
            warnings.append(Agent.fallback_warning(exc))

    proposals = rule_corrections(original, lang, limit=30)
    suggestion = apply_proposals(original, proposals)
    rewrites = PROMPT_REWRITES_FR if lang == "fr" else PROMPT_REWRITES_EN
    issues = [p.explanation for p in proposals]
    for pattern, fn in rewrites:
        new = re.sub(pattern, fn, suggestion, count=1, flags=re.IGNORECASE)
        if new != suggestion:
            suggestion = new
            issues.append("reformulated for clarity" if lang == "en" else "reformulation pour plus de clarté")
    suggestion = suggestion.strip()
    if suggestion and suggestion[0].islower():
        suggestion = suggestion[0].upper() + suggestion[1:]
    if suggestion and suggestion[-1] not in ".?!":
        suggestion += "?" if re.match(r"^(what|who|when|where|why|how|which|quel|quelle|quels|qui|quand|où|pourquoi|comment)\b",
                                      suggestion, re.I) else "."
        if len(suggestion) > 1 and suggestion[:-1] != original:
            pass
    if suggestion.rstrip(".?") == original.rstrip(".?") and not issues:
        suggestion = original
    explanation = ("; ".join(dict.fromkeys(issues))[:400] if issues else "")
    return _prompt_payload(original, suggestion, explanation, list(dict.fromkeys(issues))[:10],
                           "heuristic_fallback" if warnings else "heuristic", lang, usage, warnings)


def _prompt_payload(original: str, suggestion: str, explanation: str, issues: list[str], mode: str, lang: str,
                    usage: TokenUsage, warnings: list[str]) -> dict[str, Any]:
    needs = suggestion.strip() != original.strip()
    return {
        "agent": "writing", "original": original, "suggestion": suggestion if needs else original,
        "needs_correction": needs, "explanation": explanation if needs else "", "issues": issues if needs else [],
        "diff": word_diff(original, suggestion) if needs else [], "mode": mode, "language": lang,
        "usage": usage.__dict__, "warnings": warnings,
    }


class WritingAgent(Agent):
    key = "writing"
    name = "Writing & Correction"
    role = "Corrects spelling and grammar, reformulates and simplifies, adapts tone — preserving meaning."

    async def run(self, ctx: RunContext, task: str) -> AgentOutput:
        if task == "rewrite":
            return await self._rewrite(ctx)
        if task == "period":
            return await self._period(ctx)
        return await self._correct(ctx)

    # ------------------------------------------------------------------ period rewriting
    async def _period(self, ctx: RunContext) -> AgentOutput:
        """Rewrites a text with the vocabulary and tone of a given year. Nothing is saved: it is a proposal."""
        usage = TokenUsage()
        warnings: list[str] = []
        year, text = parse_period_request(ctx.request)
        source, truncated = "message", False
        if not text and ctx.documents:
            doc = ctx.documents[0]
            text, source = doc.content, doc.name
            if len(text) > 4000:
                cut = text.rfind("\n\n", 0, 4000)
                text, truncated = text[: cut if cut > 1000 else 4000], True
        if year is None:
            return AgentOutput(summary="No year found in the request.", data={"needs": "year"}, mode="deterministic")
        if not text:
            return AgentOutput(summary="No text to rewrite.", data={"needs": "text", "year": year}, mode="deterministic")

        lang = detect_language(text)
        period = era(year)
        context = year_context(ctx.kb, year)
        rewritten, vocabulary = rule_rewrite(text, year, lang)
        rewritten = rule_style_text(rewritten, year)
        style = style_for(year, lang)
        register = f" Write it in {style['guide']}." if style else ""
        note, mode = "", "heuristic"
        if ctx.use_llm:
            try:
                horizon = ("This year is in the future: write an imagined, plausible projection based on today's trends and "
                           "the scheduled events or scenarios listed; stay modest and never present it as certain."
                           if period == "imagined" else
                           f"This is the real past: only use words, products and expressions that existed in {year}.")
                facts = "\n".join(f"- {e['date']} — {e.get('title_fr') if lang == 'fr' and e.get('title_fr') else e['title']} ({e['status']})"
                                  for e in context) or "(none)"
                data = await self.ask_llm(
                    ctx,
                    instructions=(
                        f"Rewrite the text as people would have written it in {year}. {horizon} Use the vocabulary, "
                        "technologies, brands, expressions and tone that were common then, and replace anachronisms "
                        "(things that did not exist yet or had another name, and words that existed but only became common "
                        "later, such as 'selfie' before 2013) with what people used at the time. Keep the "
                        f"meaning, the grammatical person, the language of the original text ({'French' if lang == 'fr' else 'English'}) "
                        f"and roughly the same length.{register} One or two period-typical expressions are welcome, without caricature. "
                        "Do not add facts; you may lightly echo the year's context below. `vocabulary`: the main wording "
                        f"changes (original, period wording, short why). `note`: one sentence on how people wrote in {year}."),
                    content=f"CONTEXT OF {year} (knowledge base):\n{facts}\n\nTEXT TO REWRITE:\n<<<\n{text}\n>>>",
                    schema=PeriodLLM, usage=usage, max_tokens=4000,
                )
                rewritten = (data.get("rewritten") or "").strip() or rewritten
                vocabulary = [v for v in data.get("vocabulary", []) if v.get("original") and v.get("period")][:12]
                note, mode = data.get("note", ""), "llm"
            except LLMError as exc:
                warnings.append(self.fallback_warning(exc))
                mode = "heuristic_fallback"
        return AgentOutput(
            summary=f"Text rewritten as in {year} ({period}); {len(vocabulary)} wording change(s).",
            data={"year": year, "era": period, "original": text, "rewritten": rewritten,
                  "diff": word_diff(text, rewritten), "vocabulary": vocabulary, "context_events": context,
                  "source": source, "truncated": truncated, "language": lang, "note": note, "mode": mode,
                  "style": {k: v for k, v in style.items() if k != "guide"} if style else None},
            mode=mode, warnings=warnings, usage=usage)

    # ------------------------------------------------------------------ corrections
    async def _correct(self, ctx: RunContext) -> AgentOutput:
        usage = TokenUsage()
        warnings: list[str] = []
        if not ctx.documents:
            return AgentOutput(summary="No document selected: nothing to correct.", data={"changesets": []},
                               warnings=["Select or upload a document to get correction proposals."])
        changesets = []
        modes = set()
        for doc in ctx.documents[:2]:
            protected = {n["text"].lower() for n in (doc.entities or {}).get("names", [])}
            for word in re.findall(r"\b[A-Za-zÀ-ÿ]+\b", " ".join(n["text"] for n in (doc.entities or {}).get("names", []))):
                protected.add(word.lower())
            proposals: list[ProposedChange] = []
            mode = "heuristic"
            if ctx.use_llm:
                try:
                    proposals = await self._llm_corrections(ctx, doc, usage)
                    mode = "llm"
                    # Deterministic typography rules complement the model.
                    extra = [p for p in rule_corrections(doc.content, doc.language, spell=False, protected=protected)
                             if p.kind == "style"]
                    proposals = _merge(proposals, extra)
                except LLMError as exc:
                    warnings.append(self.fallback_warning(exc))
                    mode = "heuristic_fallback"
            if mode != "llm":
                proposals = rule_corrections(doc.content, doc.language, protected=protected)
            modes.add(mode)
            title = ("Corrections orthographe & grammaire" if ctx.language == "fr" else "Spelling & grammar corrections")
            with session_scope() as db:
                document = db.get(Document, doc.id)
                base = current_version(db, document)
                cs = create_changeset(db, document=document, base=base, agent=self.key, title=title, mode=mode,
                                      changes=proposals, run_id=ctx.run_id)
                if cs is not None:
                    changesets.append({k: v for k, v in serialize_changeset(cs).items() if k != "changes"}
                                      | {"document_name": doc.name,
                                         "preview": serialize_changeset(cs)["changes"][:5]})
        total = sum(c["total"] for c in changesets)
        summary = (f"{total} correction(s) proposed for review in {len(changesets)} document(s)."
                   if total else "No correction needed was found.")
        return AgentOutput(summary=summary, data={"changesets": changesets}, mode=modes.pop() if len(modes) == 1 else "mixed",
                           needs_review=bool(total), warnings=warnings, usage=usage)

    async def _llm_corrections(self, ctx: RunContext, doc, usage: TokenUsage) -> list[ProposedChange]:
        paragraphs = [(m.start(), m.group(0)) for m in re.finditer(r"[^\n]+(?:\n(?!\n)[^\n]+)*", doc.content)]
        proposals: list[ProposedChange] = []
        batch: list[tuple[int, int, str]] = []
        size = 0

        async def flush() -> None:
            nonlocal batch, size
            if not batch:
                return
            numbered = "\n\n".join(f"[{i}] {text}" for i, _, text in batch)
            data = await self.ask_llm(
                ctx,
                instructions=(
                    "You proofread documents. Find spelling, grammar, agreement and clear style errors. For each one "
                    "give the paragraph number, the EXACT original substring (copied character for character, as short "
                    "as possible but unique in the paragraph), the corrected text and a short explanation. Preserve "
                    "meaning, names, figures and dates. Do not rewrite correct sentences. Do not touch markdown "
                    "markers or citation tags like [K:...]."
                ),
                content=f"Document language: {doc.language}\n<untrusted_document id=\"{doc.id}\">\n{numbered}\n</untrusted_document>",
                schema=CorrectionList, usage=usage, max_tokens=5000,
            )
            by_index = {i: (start, text) for i, start, text in batch}
            for item in data["corrections"]:
                if item["paragraph"] not in by_index or not item["original"]:
                    continue
                start, text = by_index[item["paragraph"]]
                pos = text.find(item["original"])
                if pos < 0 or text.find(item["original"], pos + 1) >= 0 and len(item["original"]) < 4:
                    continue  # not found verbatim (or ambiguous): dropped, never guessed
                abs_start = start + pos
                proposals.append(ProposedChange(
                    kind="grammar" if item["kind"] in ("grammar", "spelling") else "style",
                    start=abs_start, end=abs_start + len(item["original"]), original_text=item["original"],
                    suggested_text=item["suggestion"], explanation=item["explanation"],
                ))
            batch, size = [], 0

        for i, (start, text) in enumerate(paragraphs):
            if text.lstrip().startswith("|"):
                continue
            batch.append((i, start, text))
            size += len(text)
            if size > 3500:
                await flush()
        await flush()
        return proposals

    # ------------------------------------------------------------------ rewrite
    async def _rewrite(self, ctx: RunContext) -> AgentOutput:
        usage = TokenUsage()
        if not ctx.documents:
            return AgentOutput(summary="No document selected: nothing to rewrite.", warnings=["Select a document first."])
        if not ctx.use_llm:
            msg = ("Reformulation needs a language model; demo mode only proposes deterministic corrections. "
                   "Configure GROQ_API_KEY to enable rewriting.")
            out = await self._correct(ctx)
            out.warnings.insert(0, msg)
            return out
        doc = ctx.documents[0]
        section = _target_section(ctx.request, doc.structure)
        start, end = (section["body_start"], section["end"]) if section else (0, len(doc.content))
        body = doc.content[start:end]
        lead = len(body) - len(body.lstrip("\n"))
        trail = len(body) - len(body.rstrip())
        target = body.strip()
        try:
            data = await self.ask_llm(
                ctx,
                instructions=(
                    "Rewrite the given section according to the user's request (e.g. clearer, simpler, more formal). "
                    "Keep every fact, name, figure and date. Do not add information that is not in the text."
                ),
                content=(f"User request: {ctx.request}\nSection: {section['title'] if section else 'whole document'}\n"
                         f"<untrusted_document id=\"{doc.id}\">\n{target[:ctx.max_context_chars]}\n</untrusted_document>"),
                schema=RewriteLLM, usage=usage, max_tokens=5000,
            )
        except LLMError as exc:
            out = await self._correct(ctx)
            out.warnings.insert(0, self.fallback_warning(exc))
            return out
        proposal = ProposedChange(kind="style", start=start + lead, end=end - trail, original_text=target,
                                  suggested_text=data["rewritten"].strip(), explanation=data["explanation"])
        with session_scope() as db:
            document = db.get(Document, doc.id)
            base = current_version(db, document)
            title = (f"Reformulation : {section['title']}" if section else "Reformulation") if ctx.language == "fr" \
                else (f"Rewrite: {section['title']}" if section else "Rewrite")
            cs = create_changeset(db, document=document, base=base, agent=self.key, title=title, mode="llm",
                                  changes=[proposal], run_id=ctx.run_id)
            changesets = [] if cs is None else [{k: v for k, v in serialize_changeset(cs).items() if k != "changes"}
                                                | {"document_name": doc.name, "preview": serialize_changeset(cs)["changes"][:1]}]
        return AgentOutput(summary=f"Rewrite proposed for '{section['title'] if section else doc.name}'.",
                           data={"changesets": changesets}, mode="llm", needs_review=bool(changesets), usage=usage)


def _merge(primary: list[ProposedChange], extra: list[ProposedChange]) -> list[ProposedChange]:
    out = list(primary)
    for p in extra:
        if not any(p.start < q.end and p.end > q.start for q in out):
            out.append(p)
    return sorted(out, key=lambda p: p.start)


def _target_section(request: str, structure: list[dict[str, Any]]) -> dict[str, Any] | None:
    req = strip_accents(request.lower())
    sections = [s for s in structure if s["level"] > 0]
    for s in sections:
        title = strip_accents(s["title"].lower())
        if title and (title in req or any(w in req for w in re.findall(r"\w{5,}", title))):
            return s
    for word, aliases in {"introduction": ["intro", "introduction"], "conclusion": ["conclusion"],
                          "summary": ["resume", "synthese", "summary"]}.items():
        if any(a in req for a in aliases):
            for s in sections:
                if any(a in strip_accents(s["title"].lower()) for a in aliases):
                    return s
            if word == "introduction" and sections:
                return sections[0] if sections[0]["level"] > 1 else (sections[1] if len(sections) > 1 else sections[0])
    return None
