"""Deterministic extraction of dates, years, figures, percentages, amounts and proper names (FR/EN).

Each mention keeps its character offsets so the UI can highlight it and agents can cite it.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
    "nov": 11, "dec": 12,
}
_MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))

DATE_PATTERNS = [
    # 14 January 2011 / 14 janvier 2011 / 1er mars 2020
    re.compile(rf"\b(?P<d>\d{{1,2}})(?:er|st|nd|rd|th)?\s+(?P<m>{_MONTH_ALT})\.?\s+(?P<y>(19|20)\d{{2}})\b", re.I),
    # January 14, 2011
    re.compile(rf"\b(?P<m>{_MONTH_ALT})\.?\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>(19|20)\d{{2}})\b", re.I),
    # 2011-01-14
    re.compile(r"\b(?P<y>(19|20)\d{2})-(?P<m>\d{1,2})-(?P<d>\d{1,2})\b"),
    # 14/01/2011
    re.compile(r"\b(?P<d>\d{1,2})[/.](?P<m>\d{1,2})[/.](?P<y>(19|20)\d{2})\b"),
    # March 2021 / mars 2021
    re.compile(rf"\b(?P<m>{_MONTH_ALT})\.?\s+(?P<y>(19|20)\d{{2}})\b", re.I),
]
YEAR_RE = re.compile(r"(?<![\d.,/-])(?P<y>(19|20)\d{2})(?![\d%/-]|[.,]\d|\s?%)")
PERCENT_RE = re.compile(r"(?<![\w.,])(?P<v>\d{1,3}(?:[.,]\d+)?)\s?(?:%|pour\s?cent|percent|per cent)", re.I)
MONEY_RE = re.compile(
    r"(?P<pre>[$€£]|USD|EUR|TND|DT)?\s?(?P<v>\d{1,3}(?:[ ,. ]\d{3})*(?:[.,]\d+)?)\s?"
    r"(?P<scale>milliards?|billions?|millions?|mds?|bn|m|k|mille|thousand)?\s?"
    r"(?:d['’]\s?|de\s)?(?P<post>[$€£]|USD|EUR|euros?|dollars?|dinars?|TND|DT)?(?![\w%])",
    re.I,
)
NUMBER_UNIT_RE = re.compile(
    r"(?<![\w.,])(?P<v>\d{1,3}(?:[ ,. ]\d{3})*(?:[.,]\d+)?|\d+)\s?(?P<unit>employés|employees|salariés|people|personnes|"
    r"clients|customers|users|utilisateurs|km|kilomètres|kilometres|kg|tonnes|tons|jours|days|mois|months|ans|years|"
    r"heures|hours|sites|projets|projects|pays|countries|agences|branches|stores|magasins)\b",
    re.I,
)
NAME_RE = re.compile(r"\b([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’\-]+(?:\s+(?:de|du|des|la|le|of|the|and|et|d’|d')?\s*[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’\-]+)+)")
ACRONYM_RE = re.compile(r"\b([A-Z]{2,}(?:-\d+)?)\b")

_NAME_STOP = {"The", "Le", "La", "Les", "In", "En", "Dans", "This", "Ce", "Cette", "Un", "Une", "A", "An", "Il", "Elle",
              "Nous", "We", "Our", "Notre", "Selon", "According"}


def _scale(value: float, scale: str | None) -> float:
    if not scale:
        return value
    s = scale.lower()
    if s.startswith(("milliard", "billion", "md", "bn")):
        return value * 1e9
    if s.startswith(("million", "m")):
        return value * 1e6
    if s in ("k", "mille", "thousand"):
        return value * 1e3
    return value


def parse_number(raw: str) -> float | None:
    s = raw.replace(" ", " ").strip()
    if re.fullmatch(r"\d{1,3}([ ,.]\d{3})+", s) and not re.fullmatch(r"\d{1,3}[.,]\d{3}", s):
        s = re.sub(r"[ ,.]", "", s)  # thousands separators
    elif re.fullmatch(r"\d{1,3} \d{3}", s):
        s = s.replace(" ", "")
    else:
        s = s.replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def extract_entities(text: str) -> dict[str, Any]:
    dates: list[dict[str, Any]] = []
    taken: list[tuple[int, int]] = []

    def overlaps(a: int, b: int) -> bool:
        return any(a < e and b > s for s, e in taken)

    for pattern in DATE_PATTERNS:
        for m in pattern.finditer(text):
            if overlaps(m.start(), m.end()):
                continue
            month_raw = m.group("m")
            month = MONTHS.get(month_raw.lower().rstrip("."), None) if not month_raw.isdigit() else int(month_raw)
            if not month or month > 12:
                continue
            day = int(m.group("d")) if "d" in m.groupdict() and m.group("d") else None
            if day is not None and not 1 <= day <= 31:
                continue
            year = int(m.group("y"))
            iso = f"{year:04d}-{month:02d}" + (f"-{day:02d}" if day else "")
            dates.append({"text": m.group(0), "start": m.start(), "end": m.end(), "iso": iso, "year": year,
                          "precision": "day" if day else "month"})
            taken.append((m.start(), m.end()))
    for m in YEAR_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        dates.append({"text": m.group(0), "start": m.start(), "end": m.end(), "iso": m.group("y"),
                      "year": int(m.group("y")), "precision": "year"})
        taken.append((m.start(), m.end()))
    dates.sort(key=lambda d: d["start"])

    percentages = []
    for m in PERCENT_RE.finditer(text):
        value = parse_number(m.group("v"))
        if value is not None:
            percentages.append({"text": m.group(0), "start": m.start(), "end": m.end(), "value": value})
            taken.append((m.start(), m.end()))

    amounts = []
    for m in MONEY_RE.finditer(text):
        if not (m.group("pre") or m.group("post")) or overlaps(m.start("v"), m.end("v")):
            continue
        value = parse_number(m.group("v"))
        if value is None:
            continue
        currency = (m.group("pre") or m.group("post") or "").strip()
        amounts.append({"text": m.group(0).strip(), "start": m.start(), "end": m.end(),
                        "value": _scale(value, m.group("scale")), "currency": _currency(currency)})
        taken.append((m.start(), m.end()))

    figures = []
    for m in NUMBER_UNIT_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        value = parse_number(m.group("v"))
        if value is not None:
            figures.append({"text": m.group(0), "start": m.start(), "end": m.end(), "value": value,
                            "unit": m.group("unit").lower()})

    names = Counter()
    for m in NAME_RE.finditer(text):
        name = m.group(1).strip()
        first = name.split()[0]
        if first in _NAME_STOP:
            name = " ".join(name.split()[1:])
        if len(name) > 3 and " " in name:
            names[name] += 1
    acronyms = Counter(a for a in ACRONYM_RE.findall(text) if a not in {"I", "II", "III", "IV", "TODO", "TBD", "OK"})

    return {
        "dates": dates,
        "percentages": percentages,
        "amounts": amounts,
        "figures": figures,
        "names": [{"text": n, "count": c} for n, c in names.most_common(25)],
        "acronyms": [{"text": a, "count": c} for a, c in acronyms.most_common(15)],
    }


def _currency(symbol: str) -> str:
    s = symbol.lower()
    if s in ("€", "eur", "euro", "euros"):
        return "EUR"
    if s in ("$", "usd", "dollar", "dollars"):
        return "USD"
    if s == "£":
        return "GBP"
    if s in ("tnd", "dt", "dinar", "dinars"):
        return "TND"
    return symbol.upper()
