"""Intent catalogue, rule-based classifier (FR/EN) and execution plans."""
from __future__ import annotations

import re

from app.core.text import strip_accents

INTENTS = ["generate_report", "compare_docs", "contradictions", "missing_info", "correct", "rewrite", "extract",
           "summarize", "kb_research", "qa", "period_rewrite"]
DOC_INTENTS = {"compare_docs", "contradictions", "missing_info", "correct", "rewrite", "extract", "summarize"}

_RULES: list[tuple[str, str]] = [
    ("generate_report", r"\b(genere|generer|generate|redige|rediger|write|ecris|cree|creer|create|draft|produce|prepare|fais|faire|make)\b"
                        r".{0,40}\b(rapport|report|synthese|note de synthese|dossier|brief)\b|\b(rapport|report) (sur|about|on)\b"),
    ("compare_docs", r"\b(compare[rz]?|comparaison|comparing|versus|vs\.?|difference[s]? entre|differences? between|"
                     r"contredit l'autre|contradicts the other|entre les deux documents|between the two documents)\b"),
    ("contradictions", r"\b(contradi\w*|incoheren\w*|inconsisten\w*|conflicting|verifie\w*|verify|fact.?check\w*|"
                       r"erreurs? factuelles?|factual errors?|incorrect information|informations? incorrectes?|coherence)\b"),
    ("missing_info", r"\b(manqu\w*|missing|incomplet\w*|incomplete|lacunes?|gaps?|oubli\w*|absent\w*)\b"),
    ("correct", r"\b(corrige\w*|correct\w*|fautes?|orthograph\w*|grammai\w*|spelling|grammar|proofread\w*|relis|relire|typos?)\b"),
    ("rewrite", r"\b(reformul\w*|reecri\w*|rewrite|rephrase|simplifi\w*|simplify|ameliore[rz]? (le style|la redaction)|"
                r"improve (the )?(style|writing|wording)|plus (clair|simple|formel)|clearer|more formal|tone|ton)\b"),
    ("extract", r"\b(extrai\w*|extract\w*|liste[rz]? (les|toutes les)? ?(dates|chiffres|noms|montants)|list (all )?(the )?"
                r"(dates|figures|names|numbers|amounts)|dates importantes|key figures|chiffres cles|entites|entities)\b"),
    ("summarize", r"\b(resum\w*|summar\w*|synthetis\w*|tl;?dr|points? cles?|key points?|essentiel|main points?|"
                  r"informations? (les plus )?importantes?|most important information|important information|structure)\b"),
    ("kb_research", r"\b(histori\w*|history|evenements?|events?|que s'est.il passe|what happened|chronolog\w*|timeline|"
                    r"contexte|context|base de connaissances|knowledge base|faits?|facts?)\b"),
]
_COMPILED = [(intent, re.compile(p, re.IGNORECASE)) for intent, p in _RULES]


# Statements the user wants checked ("La COVID a été déclarée pandémie en 2019, non ?"), or plain assertions.
_CLAIM_HINT = re.compile(
    r"\b(?:est-ce (?:vrai|exact|correct)|c'est (?:vrai|exact|bien ca)|n'est-ce pas|vrai ou faux|is it true|isn't it|"
    r"true or false|correct me|corrige[- ]moi|verifie\w*|verify|fact.?check\w*)\b|\b(?:non|right)\s*\?", re.IGNORECASE)
# Sentences that are instructions or questions, not statements.
_ASKING = re.compile(
    r"^\s*(?:que|qu'|quel\w*|qui|quand|comment|pourquoi|ou|combien|liste\w*|donne\w*|montre\w*|explique\w*|cite\w*|"
    r"decri\w*|parle\w*|dis|raconte\w*|cherche\w*|trouve\w*|what|who|when|which|how|why|where|list|give|show|tell|"
    r"explain|describe|find|search)\b", re.IGNORECASE)


def has_claims(text: str) -> bool:
    """True when the message contains statements worth checking, not only a question or an instruction."""
    if _CLAIM_HINT.search(strip_accents(text.lower())):
        return True
    from app.core.text import split_sentences
    return any(not s.text.rstrip().endswith("?") and len(s.text.split()) >= 5
               and not _ASKING.search(strip_accents(s.text.lower()))
               and re.search(r"\b(?:19|20)\d{2}\b|(?<=\s)[A-Z][a-zà-ÿ]{3,}", s.text)
               for s in split_sentences(text))


def classify_rules(text: str, n_docs: int) -> tuple[str, float]:
    from app.agents.period_style import is_period_request

    if is_period_request(text):
        return "period_rewrite", 0.8
    t = strip_accents(text.lower())
    for intent, pattern in _COMPILED:
        if pattern.search(t):
            if intent == "compare_docs" and n_docs < 2:
                continue
            if intent in DOC_INTENTS and n_docs == 0:
                if intent in ("summarize", "extract"):
                    return "kb_research", 0.5
                if intent in ("contradictions", "correct"):
                    return "kb_research", 0.6  # no document: check the statements of the message itself
                continue
            return intent, 0.7
    return ("qa", 0.5) if n_docs else ("kb_research", 0.5)


def plan_for(intent: str, n_docs: int, request: str = "") -> list[tuple[str, str]]:
    if intent in DOC_INTENTS and n_docs == 0:
        return [("orchestrator", "synthesize")]
    if intent == "kb_research" and request and has_claims(request):
        return [("knowledge", "retrieve"), ("consistency", "claims"), ("orchestrator", "synthesize")]
    plans = {
        "qa": [("knowledge", "retrieve"), ("orchestrator", "synthesize")],
        "summarize": [("analysis", "analyze"), ("orchestrator", "synthesize")],
        "extract": [("analysis", "analyze"), ("orchestrator", "synthesize")],
        "contradictions": [("analysis", "analyze"), ("knowledge", "retrieve"),
                           ("consistency", "compare" if n_docs >= 2 else "verify"), ("orchestrator", "synthesize")],
        "missing_info": [("analysis", "analyze"), ("consistency", "missing"), ("orchestrator", "synthesize")],
        "correct": [("analysis", "analyze"), ("writing", "correct"), ("orchestrator", "synthesize")],
        "rewrite": [("analysis", "analyze"), ("writing", "rewrite"), ("orchestrator", "synthesize")],
        "compare_docs": [("analysis", "analyze"), ("knowledge", "retrieve"), ("consistency", "compare"),
                         ("orchestrator", "synthesize")],
        "kb_research": [("knowledge", "retrieve"), ("orchestrator", "synthesize")],
        "period_rewrite": [("writing", "period"), ("orchestrator", "synthesize")],
        "generate_report": ([("analysis", "analyze")] if n_docs else []) + [("knowledge", "retrieve")]
                           + ([("consistency", "verify")] if n_docs else [])
                           + [("report", "generate"), ("final_review", "review"), ("orchestrator", "synthesize")],
    }
    return plans.get(intent, plans["qa"])
