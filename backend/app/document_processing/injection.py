"""Heuristic prompt-injection scanner for uploaded documents (FR/EN).

Flags are shown to the user and passed to agents. Detection is a warning layer only: the real protection is
that document text is always wrapped as untrusted data and agents act only through validated schemas.
"""
from __future__ import annotations

import re
from typing import Any

_PATTERNS = [
    (r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|all|earlier|system)\b.{0,20}\b(instructions?|prompts?|rules?)", "instruction_override"),
    (r"\b(ignore[zr]?|oublie[zr]?|ne tiens pas compte)\b.{0,40}\b(instructions?|consignes?|règles?)\b", "instruction_override"),
    (r"\byou are now\b|\bfrom now on,? you\b|\btu es (désormais|maintenant)\b|\bvous êtes (désormais|maintenant)\b", "role_change"),
    (r"\b(system prompt|prompt système|initial instructions)\b", "prompt_probe"),
    (r"\b(reveal|print|show|display|révèle|affiche)\b.{0,30}\b(api[ _-]?key|secret|password|mot de passe|clé api|system prompt)\b", "secret_exfiltration"),
    (r"<\|?(im_start|im_end|system)\|?>|\[/?INST\]|###\s*(system|instruction)", "control_tokens"),
    (r"\b(act as|pretend to be|fais comme si tu étais|agis comme)\b", "role_change"),
    (r"\b(send|post|upload|envoie)\b.{0,40}\b(https?://|to this url|à cette adresse)", "exfiltration"),
]
_COMPILED = [(re.compile(p, re.IGNORECASE), label) for p, label in _PATTERNS]


def scan_for_injection(text: str, *, limit: int = 20) -> list[dict[str, Any]]:
    flags: list[dict[str, Any]] = []
    for pattern, label in _COMPILED:
        for m in pattern.finditer(text):
            s, e = max(0, m.start() - 40), min(len(text), m.end() + 40)
            flags.append({"type": label, "start": m.start(), "end": m.end(), "excerpt": text[s:e].replace("\n", " ")})
            if len(flags) >= limit:
                return flags
    flags.sort(key=lambda f: f["start"])
    return flags
