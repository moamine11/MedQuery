"""Public dataclass models for the MedQuery query-processing module."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Literal


Role = Literal["user", "assistant"]
Language = Literal["fr", "ar", "en", "mixed"]
Intent = Literal[
    "treatment",
    "dosage",
    "contraindication",
    "monitoring",
    "protocol_lookup",
    "other",
]
SearchKind = Literal["original", "normalized", "rewritten", "expanded"]


@dataclass(frozen=True)
class Turn:
    """One conversation turn."""

    role: Role
    text: str
    processed: ProcessedQuery | None = None

    def __post_init__(self) -> None:
        if self.role not in ("user", "assistant"):
            raise ValueError("Turn role must be 'user' or 'assistant'")


@dataclass(frozen=True)
class LanguageSegment:
    """A contiguous language segment in the original text."""

    text: str
    language: Language
    start: int
    end: int
    confidence: float = 0.0


@dataclass(frozen=True)
class Entity:
    """A medical or contextual entity mentioned by the query."""

    type: Literal["disease", "drug", "patient_group", "other"]
    text: str
    normalized: str
    span: tuple[int, int]


@dataclass(frozen=True)
class Negation:
    """A negated term and the approximate scope of the negation."""

    term: str
    scope: str


@dataclass(frozen=True)
class ProtectedTerm:
    """A term that query processing must not alter."""

    kind: Literal["drug", "number", "unit"]
    text: str
    span: tuple[int, int]


@dataclass(frozen=True)
class SearchQuery:
    """A query variant offered to the retrieval module."""

    text: str
    kind: SearchKind
    language: Language


@dataclass(frozen=True)
class PopulationFilter:
    """Soft or explicit patient-population filters."""

    pregnancy: bool | None = None
    pediatric: bool | None = None
    elderly: bool | None = None
    sex: str | None = None
    age_range: tuple[int, int] | None = None


@dataclass(frozen=True)
class Filters:
    """Soft retrieval filters; none are required to exist in the query."""

    language: Language | None = None
    country: str = "DZ"
    population: PopulationFilter = field(default_factory=PopulationFilter)
    document_categories: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Ambiguity:
    """An unresolved term or interpretation that must not be guessed."""

    term: str
    reason: str
    span: tuple[int, int] | None = None


@dataclass(frozen=True)
class ProcessedQuery:
    """Complete public result of the query-processing pipeline."""

    original: str
    normalized: str
    language: Language
    language_segments: list[LanguageSegment]
    intent: Intent
    intent_confidence: float
    entities: list[Entity]
    negations: list[Negation]
    protected_terms: list[ProtectedTerm]
    search_queries: list[SearchQuery]
    filters: Filters
    ambiguities: list[Ambiguity]
    needs_clarification: bool
    is_followup: bool
    resolved_from_history: bool
    pipeline_version: str

    def to_dict(self) -> dict:
        """Return a JSON-compatible dictionary."""

        return asdict(self)

    def to_json(self, *, indent: int | None = None) -> str:
        """Serialize the processed query to UTF-8-compatible JSON."""

        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)
