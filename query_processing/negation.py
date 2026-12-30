"""Negation detection that preserves the original cue and term scope."""

from __future__ import annotations

import re

from .models import Negation


NEGATION_PATTERNS = (
    r"absence\s+de",
    r"sans",
    r"pas\s+de",
    r"\bne\b",
    r"\bpas\b",
    r"\bnon\b",
    r"\bno\b",
    r"\bwithout\b",
    r"\bnever\b",
    r"بدون",
    r"لا",
    r"غير",
    r"عدم",
)

NEGATION_RE = re.compile(
    "|".join(f"(?:{pattern})" for pattern in NEGATION_PATTERNS),
    re.IGNORECASE,
)


def detect_negations(text: str) -> list[Negation]:
    """Return negation cues and approximate clause scopes."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")

    results: list[Negation] = []
    for match in NEGATION_RE.finditer(text):
        end = match.end()
        scope = text[end:].strip()
        scope = re.split(r"(?<=[.!؟?])|\b(?:and|but|et|mais|أو)\b", scope, maxsplit=1)[0].strip()
        scope = scope.strip(" ,;")
        cue = text[match.start():match.end()]
        results.append(Negation(term=cue, scope=scope))

    unique: list[Negation] = []
    seen: set[tuple[str, str]] = set()
    for result in results:
        key = (result.term, result.scope)
        if key not in seen:
            seen.add(key)
            unique.append(result)
    return unique
