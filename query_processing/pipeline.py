"""Small, replaceable query-processing stages.

The default pipeline is intentionally conservative: it changes no clinical text.
It supplies language metadata and a history/follow-up marker, but it does not
invent entities, negations, intent, expansions, or retrieval filters.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Protocol

from .models import (
    Filters,
    Language,
    LanguageSegment,
    ProcessedQuery,
    SearchQuery,
    Turn,
)


PIPELINE_VERSION = "0.1.0-stub"

_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
_LATIN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")
_LATIN_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+")

_FRENCH_MARKERS = {
    "à",
    "chez",
    "dose",
    "quelle",
    "quel",
    "quelles",
    "quels",
    "le",
    "la",
    "les",
    "du",
    "des",
    "une",
    "pour",
    "traitement",
    "femme",
    "enceinte",
    "sans",
    "contre",
}

_ENGLISH_MARKERS = {
    "what",
    "which",
    "dosage",
    "treatment",
    "pregnant",
    "patient",
    "without",
    "contraindication",
    "contraindications",
}


def _latin_language(word: str) -> Language:
    lowered = word.lower()
    if lowered in _FRENCH_MARKERS:
        return "fr"
    if lowered in _ENGLISH_MARKERS:
        return "en"
    return "en"


def detect_language(text: str) -> tuple[Language, list[LanguageSegment]]:
    """Detect a simple conservative language layout without external models."""

    lowered = text.lower()
    has_arabic = bool(_ARABIC_RE.search(text))
    latin_words = [
        word
        for word in _LATIN_WORD_RE.findall(text)
        if len(word) >= 3
    ]
    has_latin = bool(latin_words)
    has_french = any(
        re.search(rf"(?<![A-Za-zÀ-ÖØ-öø-ÿ]){re.escape(marker)}(?![A-Za-zÀ-ÖØ-öø-ÿ])", lowered)
        for marker in _FRENCH_MARKERS
    )
    has_english = any(
        re.search(rf"(?<![A-Za-zÀ-ÖØ-öø-ÿ]){re.escape(marker)}(?![A-Za-zÀ-ÖØ-öø-ÿ])", lowered)
        for marker in _ENGLISH_MARKERS
    )

    if has_arabic and has_latin:
        overall: Language = "mixed"
    elif has_arabic:
        overall = "ar"
    elif has_latin and has_french and has_english:
        overall = "mixed"
    elif has_latin and has_french:
        overall = "fr"
    elif has_latin:
        overall = "en"
    else:
        overall = "en"

    segments: list[LanguageSegment] = []
    for match in re.finditer(
        r"[^\W\d_]+(?:['’][^\W\d_]+)*|"
        r"\d+(?:[.,]\d+)?|"
        r"[^\w\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]+",
        text,
        flags=re.UNICODE,
    ):
        token = match.group(0)
        start, end = match.span()

        if _ARABIC_RE.search(token):
            language: Language = "ar"
        elif _LATIN_RE.search(token):
            language = _latin_language(token) if overall == "mixed" else overall
        else:
            continue

        if segments and segments[-1].language == language and segments[-1].end == start:
            previous = segments[-1]
            segments[-1] = LanguageSegment(
                text=previous.text + token,
                language=previous.language,
                start=previous.start,
                end=end,
            )
        else:
            segments.append(LanguageSegment(token, language, start, end))

    if not segments:
        return overall, []
    return overall, segments


class PipelineStage(Protocol):
    """A testable stage in the query-processing chain."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        """Apply this stage and return an updated processed query."""


class LanguageStage:
    """Classify language and identify text segments."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        language, segments = detect_language(query)
        return replace(
            result,
            language=language,
            language_segments=segments,
            filters=replace(result.filters, language=language),
        )


class SearchQueryStage:
    """Provide the unmodified query as the original-search variant."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        search = SearchQuery(text=query, kind="original", language=result.language)
        return replace(result, search_queries=[search])


class HistoryStage:
    """Mark whether conversation history may make the query a follow-up."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        if not history:
            return result

        return replace(
            result,
            is_followup=True,
            resolved_from_history=False,
        )


class EmptyAnalysisStage:
    """Leave intent and entities empty in the conservative stub."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        return result


class QueryProcessingPipeline:
    """Run an ordered chain of query-processing stages."""

    def __init__(self, stages: tuple[PipelineStage, ...]) -> None:
        self.stages = stages

    def run(self, query: str, history: list[Turn] | None = None) -> ProcessedQuery:
        """Process a query without embedding, database, or retrieval calls."""

        if not isinstance(query, str):
            raise TypeError("query must be a string")

        conversation = history if history is not None else []
        if not isinstance(conversation, list):
            raise TypeError("history must be a list of Turn objects")
        if any(not isinstance(turn, Turn) for turn in conversation):
            raise TypeError("history must contain only Turn objects")

        result = ProcessedQuery(
            original=query,
            normalized=query,
            language="en",
            language_segments=[],
            intent="other",
            intent_confidence=0.0,
            entities=[],
            negations=[],
            protected_terms=[],
            search_queries=[],
            filters=Filters(),
            ambiguities=[],
            needs_clarification=False,
            is_followup=False,
            resolved_from_history=False,
            pipeline_version=PIPELINE_VERSION,
        )

        for stage in self.stages:
            result = stage.apply(query, conversation, result)
        return result


DEFAULT_PIPELINE = QueryProcessingPipeline(
    stages=(
        LanguageStage(),
        HistoryStage(),
        EmptyAnalysisStage(),
        SearchQueryStage(),
    )
)


def process_query(
    query: str,
    history: list[Turn] | None = None,
) -> ProcessedQuery:
    """Return the conservative public query-processing result."""

    return DEFAULT_PIPELINE.run(query, history)
