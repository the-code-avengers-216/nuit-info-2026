"""Small, dependency-free text utilities shared by agents (FR/EN)."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

STOPWORDS_EN = set(
    """a about above after again against all am an and any are as at be because been before being below between both but by
    can could did do does doing down during each few for from further had has have having he her here hers him his how i if in
    into is it its itself just me more most my no nor not now of off on once only or other our ours out over own same she should
    so some such than that the their theirs them then there these they this those through to too under until up very was we were
    what when where which while who whom why will with would you your yours also please need want give make about using use""".split()
)
STOPWORDS_FR = set(
    """a au aux avec ce ces cet cette dans de des du elle elles en et eux il ils je la le les leur leurs lui ma mais me même mes moi
    mon ne nos notre nous on ou où par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos votre vous y est sont
    été être avoir ont a été fait faire comme plus moins très aussi entre depuis sans sous chez ainsi donc car si leur cela ça
    ceci celui celle ceux dont lors après avant pendant tout tous toute toutes autre autres peut peuvent doit doivent merci veux
    voudrais besoin faut""".split()
)
STOPWORDS = STOPWORDS_EN | STOPWORDS_FR

_FR_MARKERS = {"le", "la", "les", "des", "est", "une", "et", "du", "pour", "dans", "que", "qui", "sur", "avec", "pas", "je",
               "nous", "vous", "rapport", "document", "corrige", "résume", "génère", "ce", "cette", "au", "aux", "sont"}
_EN_MARKERS = {"the", "is", "are", "and", "of", "to", "for", "in", "with", "that", "this", "please", "report", "document",
               "summarize", "generate", "about", "what", "which", "i", "we", "you", "it", "an", "a"}

WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9][A-Za-zÀ-ÖØ-öø-ÿ0-9'’\-]*")


def strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def detect_language(text: str) -> str:
    """Return 'fr' or 'en' using a stopword vote (good enough for routing and templates)."""
    words = [w.lower() for w in WORD_RE.findall(text)]
    fr = sum(1 for w in words if w in _FR_MARKERS)
    en = sum(1 for w in words if w in _EN_MARKERS)
    if re.search(r"[éèêàçùœ]", text.lower()):
        fr += 1
    return "fr" if fr > en else "en"


def stem(token: str) -> str:
    """Very light FR/EN stemmer: enough for keyword matching, not linguistics."""
    for suffix in ("ements", "ement", "ations", "ation", "ings", "ing", "ies", "ées", "és", "ée", "es", "s"):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def tokenize(text: str, *, keep_stopwords: bool = False) -> list[str]:
    tokens = []
    for raw in WORD_RE.findall(strip_accents(text.lower())):
        raw = raw.strip("'’-")
        if not raw:
            continue
        if not keep_stopwords and (raw in STOPWORDS or strip_accents(raw) in STOPWORDS):
            continue
        tokens.append(stem(raw))
    return tokens


@dataclass
class Sentence:
    text: str
    start: int
    end: int


_SENT_END = re.compile(r"(?<=[.!?…])\s+(?=[\"«(\[]?[A-ZÀ-ÖØ-Þ0-9])|\n{2,}|\n(?=\s*[#\-*•]|\s*\d+[.)]\s)")
_ABBREV = re.compile(r"\b(?:e\.g|i\.e|etc|vs|Mr|Mrs|Dr|M|Mme|cf|p|no|art|fig)\.$", re.IGNORECASE)


def split_sentences(text: str) -> list[Sentence]:
    """Split text into sentences, keeping exact character offsets into the original string."""
    sentences: list[Sentence] = []
    start = 0
    for match in _SENT_END.finditer(text):
        candidate = text[start : match.start()]
        if _ABBREV.search(candidate.rstrip()):
            continue
        _append_sentence(sentences, text, start, match.start())
        start = match.end()
    _append_sentence(sentences, text, start, len(text))
    return sentences


def _append_sentence(out: list[Sentence], text: str, start: int, end: int) -> None:
    segment = text[start:end]
    stripped = segment.strip()
    if not stripped:
        return
    offset = start + (len(segment) - len(segment.lstrip()))
    out.append(Sentence(text=stripped, start=offset, end=offset + len(stripped)))


def shingles(text: str, n: int = 3) -> set[tuple[str, ...]]:
    tokens = tokenize(text, keep_stopwords=True)
    return {tuple(tokens[i : i + n]) for i in range(max(0, len(tokens) - n + 1))}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)
