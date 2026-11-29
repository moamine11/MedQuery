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


class RuleBasedRewriter:
    """Generate at most two conservative variants after original/normalized."""

    def rewrite(
        self,
        original: str,
        normalized: str,
        language: Language,
        entities: list[Entity],
        protected_terms: list[ProtectedTerm] | None = None,
        negations: list[Negation] | None = None,
    ) -> list[SearchQuery]:
        variants: list[SearchQuery] = []

        expanded = build_expanded_text(normalized)
        if expanded != normalized:
            variants.append(
                SearchQuery(text=expanded, kind="expanded", language=language)
            )

        unique_entities: list[str] = []
        for entity in entities:
            if entity.text not in unique_entities:
                unique_entities.append(entity.text)
        if unique_entities:
            keyword_text = " ".join(unique_entities)
            preserved: list[str] = []
            for term in protected_terms or []:
                if term.text not in keyword_text:
                    preserved.append(term.text)
            for negation in negations or []:
                if negation.term not in keyword_text:
                    preserved.append(negation.term)
            if preserved:
                keyword_text = f"{keyword_text} {' '.join(preserved)}".strip()
            if keyword_text != normalized:
                variants.append(
                    SearchQuery(
                        text=keyword_text,
                        kind="rewritten",
                        language=language,
                    )
                )

        translated = _other_language_terms(entities)
        if translated is not None and len(variants) < 2:
            text, target_language = translated
            variants.append(
                SearchQuery(
                    text=text,
                    kind="rewritten",
                    language=target_language,
                )
            )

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
