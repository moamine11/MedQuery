"""Public query-processing API."""

from .models import (
    Ambiguity,
    Entity,
    Filters,
    LanguageSegment,
    Negation,
    PopulationFilter,
    ProcessedQuery,
    ProtectedTerm,
    SearchQuery,
    Turn,
)
from .pipeline import process_query
from .entities import DictionaryEntityExtractor
from .intent import RuleIntentClassifier
from .negation import detect_negations
from .abbreviations import build_expanded_text, expand_abbreviations
from .language import detect_language
from .normalize import normalize_query
from .rewrite import Rewriter, RuleBasedRewriter, get_retrieval_query_variants
from .followup import resolve_followup
from .filters import build_filters, population_from_entities, suggested_categories

__all__ = [
    "Ambiguity",
    "Entity",
    "Filters",
    "LanguageSegment",
    "Negation",
    "PopulationFilter",
    "ProcessedQuery",
    "ProtectedTerm",
    "SearchQuery",
    "Turn",
    "process_query",
    "detect_language",
    "normalize_query",
    "Rewriter",
    "RuleBasedRewriter",
    "get_retrieval_query_variants",
    "resolve_followup",
    "build_filters",
    "population_from_entities",
    "suggested_categories",
    "DictionaryEntityExtractor",
    "RuleIntentClassifier",
    "detect_negations",
    "build_expanded_text",
    "expand_abbreviations",
]
