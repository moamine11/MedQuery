"""Negation detection that preserves the original cue and term scope."""

from __future__ import annotations

import re

from .models import Negation


_L = r"(?<![\w\u0600-\u06FF])"  # not inside a word (Latin or Arabic)
_R = r"(?![\w\u0600-\u06FF])"
NEGATION_PATTERNS = (
    _L + r"absence\s+de" + _R,
    _L + r"sans" + _R,
    _L + r"pas\s+de" + _R,
    _L + r"ne" + _R,
    _L + r"pas" + _R,
    _L + r"non" + _R,
    _L + r"no" + _R,
    _L + r"not" + _R,
    _L + r"without" + _R,
    _L + r"never" + _R,
    _L + r"aucune?" + _R,
    _L + r"بدون" + _R,
    _L + r"لا" + _R,
    _L + r"غير" + _R,
    _L + r"عدم" + _R,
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
        # The scope ends at the first clause boundary so a negation never silently covers
        # a later, unrelated drug or dose: "Sans insuffisance rénale, puis-je donner ..."
        scope = re.split(r"[.!؟?,;:،؛()]|\b(?:and|but|et|mais|puis|or|ou|then)\b|(?<![\w\u0600-\u06FF])(?:و|أو|ثم)(?![\w\u0600-\u06FF])", scope, maxsplit=1)[0].strip()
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
