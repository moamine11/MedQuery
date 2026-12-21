"""Elliptical follow-up resolution using prior processed query context."""

from __future__ import annotations

import re

from .entities import DictionaryEntityExtractor
from .models import Ambiguity, Entity, Turn


FOLLOWUP_PREFIXES = (
    r"^(?:et|and)\b",
    r"^(?:chez|for|في|عند)\b",
    r"^(?:وكذلك|وأيضا|أيضا|وماذا)\b",
    r"^(?:what|how)\s+about\b",
    r"^(?:qu['’]en\s+est[- ]il|et\s+pour|et\s+si)\b",
    r"^(?:ماذا|وماذا)\s+عن\b",
    r"^و(?=[\u0600-\u06FF])",
)
# Short questions that start with a bare condition/population are context-dependent too.
_BARE_CONDITION_PREFIXES = (r"^(?:sans|without|بدون|avec|with|après|after|chez|in|during)\b",)
_MAX_ELLIPSIS_WORDS = 8


def is_elliptical_followup(text: str, has_own_drug: bool = False) -> bool:
    """Recognize a short context-dependent question without guessing.

    A question that names its own drug or disease is self-contained even when it
    starts with "et"/"sans", so it is not treated as elliptical.
    """

    stripped = text.strip()
    if not stripped:
        return False
    lowered = stripped.lower()
    if has_own_drug:
        return False
    if any(re.match(pattern, lowered) for pattern in FOLLOWUP_PREFIXES):
        return True
    if len(lowered.split()) <= _MAX_ELLIPSIS_WORDS:
        return any(re.match(pattern, lowered) for pattern in _BARE_CONDITION_PREFIXES)
    return False


def _previous_entities(
    history: list[Turn],
    extractor: DictionaryEntityExtractor,
) -> list[Entity]:
    candidates: list[Entity] = []
    for turn in reversed(history):
        if turn.role != "user":
            continue
        if turn.processed is not None:
            candidates.extend(turn.processed.entities)
        else:
            candidates.extend(extractor.extract(turn.text))
        if candidates:
            break
    return candidates


def resolve_followup(
    query: str,
    history: list[Turn],
    current_entities: list[Entity],
    extractor: DictionaryEntityExtractor | None = None,
) -> tuple[str, bool, bool, list[Ambiguity], list[Entity]]:
    """Resolve supported elliptical context or return clarification ambiguities."""

    own_context = any(e.type == "drug" for e in current_entities)
    if not is_elliptical_followup(query, own_context):
        return query, False, False, [], current_entities

    if not history:
        # A context-dependent question with no history must be clarified, never guessed.
        ambiguity = Ambiguity(term=query, reason="Follow-up question without previous context")
        return query, True, False, [ambiguity], current_entities

    extractor = extractor or DictionaryEntityExtractor()
    previous = _previous_entities(history, extractor)
    drugs = list({entity.normalized: entity for entity in previous if entity.type == "drug"}.values())
    diseases = list(
        {entity.normalized: entity for entity in previous if entity.type == "disease"}.values()
    )

    if not previous or (not drugs and not diseases):
        ambiguity = Ambiguity(
            term=query,
            reason="Previous drug and disease context is missing",
        )
        return query, True, False, [ambiguity], current_entities

    if len(drugs) > 1 or len(diseases) > 1:
        ambiguity = Ambiguity(
            term=query,
            reason="Several candidate drugs or diseases are present in previous context",
        )
        return query, True, False, [ambiguity], current_entities

    merged_entities = list(current_entities)
    existing = {(entity.type, entity.normalized) for entity in merged_entities}
    for entity in (*drugs[:1], *diseases[:1]):
        if (entity.type, entity.normalized) not in existing:
            merged_entities.append(entity)

    pregnancy_terms = (
        "femme enceinte",
        "enceinte",
        "pregnant",
        "pregnancy",
        "grossesse",
        "حامل",
    )
    has_pregnancy = any(term in query.lower() for term in pregnancy_terms)
    if has_pregnancy:
        pregnancy_entity = Entity(
            type="patient_group",
            text=next(
                (term for term in pregnancy_terms if term in query.lower()),
                "pregnancy",
            ),
            normalized="pregnancy",
            span=(0, 0),
        )
        if not any(entity.normalized == "pregnancy" for entity in merged_entities):
            merged_entities.append(pregnancy_entity)

    # Keep the follow-up's own words (negation, numbers, population) verbatim after the
    # inherited context, so "Et sans insuffisance rénale ?" can never lose its "sans".
    context = " ".join(entity.text for entity in (*drugs[:1], *diseases[:1]))
    resolved = f"{context} {query}".strip() if context else query
    if not resolved:
        ambiguity = Ambiguity(
            term=query,
            reason="No unambiguous previous context could be resolved",
        )
        return query, True, False, [ambiguity], current_entities

    return resolved, True, True, [], merged_entities
