"""Small, replaceable query-processing stages.

The default pipeline is intentionally conservative: it changes no clinical text.
It supplies language metadata and a history/follow-up marker, but it does not
invent entities, negations, intent, expansions, or retrieval filters.
"""

from __future__ import annotations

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
from .language import detect_language
from .normalize import normalize_query


PIPELINE_VERSION = "0.2.0"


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
        language, segments, _ = detect_language(query)
        return replace(
            result,
            language=language,
            language_segments=segments,
            filters=replace(result.filters, language=language),
        )


class SearchQueryStage:
    """Provide original and normalized query variants."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        searches = [
            SearchQuery(text=result.original, kind="original", language=result.language),
            SearchQuery(text=result.normalized, kind="normalized", language=result.language),
        ]
        if result.normalized == result.original:
            searches = searches[:1]
        return replace(result, search_queries=searches)


class NormalizationStage:
    """Normalize safely and record protected and negated terms."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        normalized, protected, negations = normalize_query(query)
        return replace(
            result,
            normalized=normalized,
            protected_terms=protected,
            negations=negations,
        )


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
        NormalizationStage(),
        SearchQueryStage(),
    )
)


def process_query(
    query: str,
    history: list[Turn] | None = None,
) -> ProcessedQuery:
    """Return the conservative public query-processing result."""

    return DEFAULT_PIPELINE.run(query, history)
