"""Intent catalogue, rule-based classifier (FR/EN) and execution plans."""
from __future__ import annotations

import re

from app.core.text import strip_accents

INTENTS = ["generate_report", "compare_docs", "contradictions", "missing_info", "correct", "rewrite", "extract",
           "summarize", "kb_research", "qa"]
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


def classify_rules(text: str, n_docs: int) -> tuple[str, float]:
    t = strip_accents(text.lower())
    for intent, pattern in _COMPILED:
        if pattern.search(t):
            if intent == "compare_docs" and n_docs < 2:
                continue
            if intent in DOC_INTENTS and n_docs == 0:
                if intent in ("summarize", "kb_research") or intent == "extract":
                    return "kb_research", 0.5
                continue
            return intent, 0.7
    return ("qa", 0.5) if n_docs else ("kb_research", 0.5)


def plan_for(intent: str, n_docs: int) -> list[tuple[str, str]]:
    if intent in DOC_INTENTS and n_docs == 0:
        return [("orchestrator", "synthesize")]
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
        "generate_report": ([("analysis", "analyze")] if n_docs else []) + [("knowledge", "retrieve")]
                           + ([("consistency", "verify")] if n_docs else [])
                           + [("report", "generate"), ("final_review", "review"), ("orchestrator", "synthesize")],
    }
    return plans.get(intent, plans["qa"])
