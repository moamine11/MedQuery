"""Conservative search-query rewriting and a pluggable rewriter interface."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal, Protocol

from .abbreviations import build_expanded_text
from .models import Entity, Language, Negation, ProtectedTerm, ProcessedQuery, SearchQuery


ENTITY_DATA = Path(__file__).with_name("data") / "entities.json"


class Rewriter(Protocol):
    """Interface for rule-based or future LLM-based query rewriting."""

    def rewrite(
        self,
        original: str,
        normalized: str,
        language: Language,
        entities: list[Entity],
        protected_terms: list[ProtectedTerm] | None = None,
        negations: list[Negation] | None = None,
    ) -> list[SearchQuery]:
        """Return conservative search variants."""


def _language_is_arabic(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", text))


def _other_language_terms(
    entities: list[Entity],
) -> tuple[str, Language] | None:
    """Translate only entity terms that exist in the editable lexicon."""

    try:
        rows = json.loads(ENTITY_DATA.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    translated: list[str] = []
    target_language: Language | None = None
    for entity in entities:
        for row in rows:
            if row["normalized"].lower() != entity.normalized.lower():
                continue
            terms = row["terms"]
            if _language_is_arabic(entity.text):
                candidates = [term for term in terms if not _language_is_arabic(term)]
                target_language = "en"
            else:
                arabic = [term for term in terms if _language_is_arabic(term)]
                candidates = arabic
                target_language = "ar"
            if candidates:
                translated.append(candidates[0])
            break

    if not translated or target_language is None:
        return None
    return " ".join(dict.fromkeys(translated)), target_language


_NUM_UNIT_KINDS = ("number", "unit")


def _cue_span(original: str, cue: str) -> tuple[int, int] | None:
    match = re.search(
        r"(?<![\w\u0600-\u06FF])" + re.escape(cue) + r"(?![\w\u0600-\u06FF])",
        original,
        re.IGNORECASE,
    )
    return match.span() if match else None


def _numeric_pieces(
    original: str,
    protected_terms: list[ProtectedTerm],
    entities: list[Entity] | None = None,
) -> list[tuple[int, int]]:
    """Spans of numbers, with an adjacent unit merged ("500 mg", "10 mg/kg").

    Numbers that are part of an entity ("type 2") are excluded: the entity carries them.
    """

    inside = [e.span for e in entities or [] if e.span != (0, 0)]
    terms = sorted(
        (
            t for t in protected_terms
            if t.kind in _NUM_UNIT_KINDS
            and not any(a <= t.span[0] and t.span[1] <= b for a, b in inside)
        ),
        key=lambda t: t.span,
    )
    spans: list[tuple[int, int]] = []
    for term in terms:
        start, end = term.span
        if spans and term.kind == "unit" and original[spans[-1][1]:start].strip() == "":
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((start, end))
    return spans


def ordered_keyword_query(
    original: str,
    entities: list[Entity],
    protected_terms: list[ProtectedTerm],
    negations: list[Negation],
) -> str | None:
    """Entity/number/negation keywords in ORIGINAL order, negation kept before its scope.

    Returns None when the structure cannot be verified (entity spans that do not point
    into the original text, or a negation cue with nothing in its scope): the caller
    must then not offer a keyword variant rather than guess.
    """

    pieces: list[tuple[int, int, str]] = []
    for entity in entities:
        start, end = entity.span
        if (start, end) == (0, 0) or original[start:end].lower() != entity.text.lower():
            if negations:
                return None
            continue
        pieces.append((start, end, original[start:end]))
    for start, end in _numeric_pieces(original, protected_terms):
        pieces.append((start, end, original[start:end]))
    for term in protected_terms:
        if term.kind == "drug":
            pieces.append((term.span[0], term.span[1], original[term.span[0]:term.span[1]]))

    scope_ends: list[int] = []
    for negation in negations:
        span = _cue_span(original, negation.term)
        if span is None:
            return None
        pieces.append((span[0], span[1], original[span[0]:span[1]]))
        scope_start = original.lower().find(negation.scope.lower(), span[1]) if negation.scope else -1
        if scope_start < 0:
            return None
        scope_ends.append(scope_start + len(negation.scope))

    if not any(True for e in entities if e.span != (0, 0)) and not any(t.kind == "drug" for t in protected_terms):
        return None  # numbers/negation alone are not a useful keyword query
    pieces.sort(key=lambda p: (p[0], -(p[1] - p[0])))
    kept: list[tuple[int, int, str]] = []
    for piece in pieces:  # drop pieces contained in an earlier, longer piece
        if kept and piece[0] < kept[-1][1]:
            continue
        kept.append(piece)
    if not kept:
        return None

    out: list[str] = []
    for index, (start, end, text) in enumerate(kept):
        out.append(text)
        nxt = kept[index + 1][0] if index + 1 < len(kept) else None
        # a comma marks where a negated scope ends, so the cue cannot read as covering later terms
        if nxt is not None and any(end <= e <= nxt for e in scope_ends if e > start):
            out[-1] = text + ","
    return " ".join(out)


def variant_preserves_meaning(
    variant: str,
    protected_terms: list[ProtectedTerm],
    negations: list[Negation],
    check_drugs: bool = True,
) -> bool:
    """A rewrite must keep every number, unit, drug and negation cue, with each cue
    still directly before the first word of what it negates."""

    lowered = variant.lower()
    for term in protected_terms:
        if term.kind == "drug" and not check_drugs:
            continue
        if term.text.lower() not in lowered:
            return False
    for negation in negations:
        first = negation.scope.split()[0] if negation.scope.split() else ""
        if not first:
            return False
        pattern = re.escape(negation.term) + r"\s+" + re.escape(first)
        if not re.search(pattern, variant, re.IGNORECASE):
            return False
    return True


class RuleBasedRewriter:
    """Generate at most two conservative variants after original/normalized.

    Every variant is checked by `variant_preserves_meaning`; a failing variant is
    dropped, never repaired by guessing.
    """

    def rewrite(
        self,
        original: str,
        normalized: str,
        language: Language,
        entities: list[Entity],
        protected_terms: list[ProtectedTerm] | None = None,
        negations: list[Negation] | None = None,
    ) -> list[SearchQuery]:
        protected = list(protected_terms or [])
        negs = list(negations or [])
        variants: list[SearchQuery] = []

        expanded = build_expanded_text(normalized)
        if expanded != normalized and variant_preserves_meaning(expanded, protected, negs):
            variants.append(SearchQuery(text=expanded, kind="expanded", language=language))

        keyword_text = ordered_keyword_query(original, entities, protected, negs)
        if (
            keyword_text
            and keyword_text != normalized
            and variant_preserves_meaning(keyword_text, protected, negs)
        ):
            variants.append(SearchQuery(text=keyword_text, kind="rewritten", language=language))

        # Cross-language variant: only for non-negated queries (a negation cue cannot be
        # translated safely from a lexicon), always carrying the original numbers/units.
        translated = _other_language_terms(entities) if not negs else None
        if translated is not None and len(variants) < 2:
            text, target_language = translated
            numeric = [original[a:b] for a, b in _numeric_pieces(original, protected, entities)]
            candidate = " ".join([text, *numeric]).strip()
            inside = [e.span for e in entities if e.span != (0, 0)]
            needed = [t for t in protected if t.kind in _NUM_UNIT_KINDS and not any(a <= t.span[0] and t.span[1] <= b for a, b in inside)]
            if variant_preserves_meaning(candidate, needed, [], check_drugs=False):
                variants.append(SearchQuery(text=candidate, kind="rewritten", language=target_language))

        return variants[:2]


def get_retrieval_query_variants(
    result: ProcessedQuery,
) -> dict[str, list[str]]:
    """Return stable original/rewrite buckets for a later retrieval comparison.

    Douaa's retrieval module can send these variants to its own evaluator
    without importing database or embedding internals.
    """

    original = [
        search.text
        for search in result.search_queries
        if search.kind == "original"
    ]
    rewritten = [
        search.text
        for search in result.search_queries
        if search.kind in ("normalized", "rewritten", "expanded")
    ]
    return {
        "original": original,
        "rewritten": rewritten,
        "all": [search.text for search in result.search_queries],
    }
