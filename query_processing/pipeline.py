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
from .entities import DictionaryEntityExtractor
from .intent import RuleIntentClassifier
from .negation import detect_negations as detect_scope_negations
from .abbreviations import build_expanded_text, expand_abbreviations
from .followup import resolve_followup
from .rewrite import RuleBasedRewriter
from .filters import build_filters


PIPELINE_VERSION = "0.4.0"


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
    """Provide original, normalized, and conservative rewriter variants."""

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
        rewriter = RuleBasedRewriter()
        searches.extend(
            rewriter.rewrite(
                result.original,
                result.normalized,
                result.language,
                result.entities,
                result.protected_terms,
                result.negations,
            )
        )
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
    """Resolve supported elliptical follow-ups without guessing."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        if not history:
            return result
        resolved, is_followup, resolved_from_history, ambiguities, entities = resolve_followup(
            query,
            history,
            result.entities,
        )
        existing_ambiguities = list(result.ambiguities)
        existing_ambiguities.extend(ambiguities)
        normalized = resolved if resolved_from_history else result.normalized
        intent = result.intent
        intent_confidence = result.intent_confidence
        if resolved_from_history:
            for turn in reversed(history):
                if turn.processed is not None:
                    intent = turn.processed.intent
                    intent_confidence = turn.processed.intent_confidence
                    break
        return replace(
            result,
            normalized=normalized,
            entities=entities,
            ambiguities=existing_ambiguities,
            needs_clarification=bool(existing_ambiguities),
            is_followup=is_followup,
            resolved_from_history=resolved_from_history,
            intent=intent,
            intent_confidence=intent_confidence,
        )


class EmptyAnalysisStage:
    """Compatibility stage retained for custom pipeline composition."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        return result


class EntityStage:
    """Extract entities with the editable dictionary extractor."""

    def __init__(self) -> None:
        self.extractor = DictionaryEntityExtractor()

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        entities = self.extractor.extract(query)
        population = result.filters.population
        pregnancy = population.pregnancy
        pediatric = population.pediatric
        elderly = population.elderly

        normalized = {entity.normalized.lower() for entity in entities}
        if "pregnancy" in normalized:
            pregnancy = True
        if "pediatric" in normalized or "infant" in normalized or "neonate" in normalized:
            pediatric = True
        if "elderly" in normalized:
            elderly = True

        filters = replace(
            result.filters,
            population=replace(
                population,
                pregnancy=pregnancy,
                pediatric=pediatric,
                elderly=elderly,
            ),
        )
        return replace(result, entities=entities, filters=filters)


class IntentStage:
    """Classify query intent with replaceable rules."""

    def __init__(self) -> None:
        self.classifier = RuleIntentClassifier()

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        intent, confidence = self.classifier.classify(query)
        return replace(
            result,
            intent=intent,
            intent_confidence=confidence,
        )


class NegationStage:
    """Detect negation cues and scopes without rewriting them."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        negations = detect_scope_negations(query)
        return replace(result, negations=negations)


class AbbreviationStage:
    """Find unambiguous expansions and flag ambiguous abbreviations."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        _, ambiguities = expand_abbreviations(query)
        existing = list(result.ambiguities)
        existing_terms = {(item.term, item.reason) for item in existing}
        for ambiguity in ambiguities:
            if (ambiguity.term, ambiguity.reason) not in existing_terms:
                existing.append(ambiguity)
        return replace(
            result,
            ambiguities=existing,
            needs_clarification=bool(existing),
        )


class FilterStage:
    """Build soft language/country/category and population filters."""

    def apply(
        self,
        query: str,
        history: list[Turn],
        result: ProcessedQuery,
    ) -> ProcessedQuery:
        resolved_text = result.normalized
        filters = build_filters(
            result.language,
            result.intent,
            result.entities,
            resolved_text,
        )
        return replace(result, filters=filters)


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
        NormalizationStage(),
        EntityStage(),
        IntentStage(),
        HistoryStage(),
        FilterStage(),
        NegationStage(),
        AbbreviationStage(),
        SearchQueryStage(),
    )
)


def process_query(
    query: str,
    history: list[Turn] | None = None,
) -> ProcessedQuery:
    """Return the conservative public query-processing result."""

    return DEFAULT_PIPELINE.run(query, history)
