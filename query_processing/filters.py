"""Query, population and document-category filter construction."""

from __future__ import annotations

import re

from .models import (
    Entity,
    Filters,
    Intent,
    Language,
    PopulationFilter,
)


DOSAGE_AND_TREATMENT_CATEGORIES = [
    "treatment_protocols",
    "pharmaceutical_formularies",
]

CONTRAINDICATION_CATEGORIES = [
    "treatment_protocols",
    "therapeutic_guidelines",
]

MONITORING_CATEGORIES = [
    "treatment_protocols",
    "therapeutic_guidelines",
]

PROTOCOL_CATEGORIES = [
    "clinical_protocols_ministry_directives",
]


def suggested_categories(intent: Intent) -> list[str]:
    """Return soft document-category preferences."""

    if intent in ("treatment", "dosage"):
        return list(DOSAGE_AND_TREATMENT_CATEGORIES)
    if intent == "contraindication":
        return list(CONTRAINDICATION_CATEGORIES)
    if intent == "monitoring":
        return list(MONITORING_CATEGORIES)
    if intent == "protocol_lookup":
        return list(PROTOCOL_CATEGORIES)
    return []


def population_from_entities(
    entities: list[Entity],
    query: str,
) -> PopulationFilter:
    """Extract only explicit population constraints from query or entities."""

    pregnancy = None
    pediatric = None
    elderly = None
    sex = None
    age_range = None

    normalized = {entity.normalized.lower() for entity in entities}
    lowered = query.lower()

    if "pregnancy" in normalized or any(
        term in lowered
        for term in ("enceinte", "pregnant", "grossesse", "حامل")
    ):
        pregnancy = True
    if "pediatric" in normalized or "infant" in normalized or "neonate" in normalized:
        pediatric = True
    if "elderly" in normalized or "personne âgée" in lowered or "elderly" in lowered:
        elderly = True

    if re.search(r"\b(femme|female|woman|امرأة)\b", lowered):
        sex = "female"
    elif re.search(r"\b(homme|male|man|رجل)\b", lowered):
        sex = "male"

    age_match = re.search(
        r"(?:age|âge|aged|ans|عام|سنة)\s*[:=]?\s*(\d{1,3})"
        r"(?:\s*(?:[-–]|إلى|to)\s*(\d{1,3}))?",
        lowered,
    )
    if age_match:
        start = int(age_match.group(1))
        end = int(age_match.group(2) or start)
        age_range = (start, end)

    return PopulationFilter(
        pregnancy=pregnancy,
        pediatric=pediatric,
        elderly=elderly,
        sex=sex,
        age_range=age_range,
    )


def build_filters(
    language: Language,
    intent: Intent,
    entities: list[Entity],
    query: str,
) -> Filters:
    """Build soft language/country/category filters and population constraints.

    Country and document categories are soft preferences. Population constraints
    should be interpreted conservatively and are not a claim of clinical status.
    """

    return Filters(
        language=language,
        country="DZ",
        population=population_from_entities(entities, query),
        document_categories=suggested_categories(intent),
    )
