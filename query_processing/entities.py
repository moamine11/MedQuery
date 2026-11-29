"""Editable dictionary entity extraction with an optional fuzzy matcher."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Literal, Protocol

from .models import Entity


EntityType = Literal["disease", "drug", "patient_group", "other"]
ENTITY_DATA = Path(__file__).with_name("data") / "entities.json"


class EntityExtractor(Protocol):
    """Interface allowing a later NER model to replace dictionary matching."""

    def extract(self, text: str) -> list[Entity]:
        """Extract entities and source spans from text."""


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    text = re.sub(r"\s+", " ", text).strip()
    return text


def load_entity_lexicon(path: str | Path | None = None) -> list[dict]:
    """Load an editable JSON entity lexicon."""

    source = Path(path) if path is not None else ENTITY_DATA
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Entity lexicon must contain a JSON list")
    return data


class DictionaryEntityExtractor:
    """Exact and high-threshold fuzzy entity extraction."""

    def __init__(
        self,
        lexicon: list[dict] | None = None,
        *,
        fuzzy_threshold: float = 92.0,
    ) -> None:
        self.lexicon = lexicon if lexicon is not None else load_entity_lexicon()
        self.fuzzy_threshold = fuzzy_threshold
        self._terms: list[tuple[str, str, EntityType]] = []
        for row in self.lexicon:
            entity_type = row["type"]
            normalized = row["normalized"]
            for term in row["terms"]:
                self._terms.append((_fold(term), normalized, entity_type))
        self._terms.sort(key=lambda item: len(item[0]), reverse=True)

    def extract(self, text: str) -> list[Entity]:
        """Find entities without altering the source query."""

        if not isinstance(text, str):
            raise TypeError("text must be a string")

        folded = _fold(text)
        results: list[Entity] = []
        occupied: list[tuple[int, int]] = []

        for term, normalized, entity_type in self._terms:
            pattern = rf"(?<![\w]){re.escape(term)}(?![\w])"
            for match in re.finditer(pattern, folded):
                span = match.span()
                if any(span[0] < end and span[1] > start for start, end in occupied):
                    continue
                source_start = span[0]
                source_text = text[source_start:span[1]]
                results.append(
                    Entity(
                        type=entity_type,
                        text=source_text,
                        normalized=normalized,
                        span=(source_start, span[1]),
                    )
                )
                occupied.append(span)

        try:
            from rapidfuzz.fuzz import ratio
        except ImportError:
            ratio = None

        if ratio is not None:
            for match in re.finditer(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'-]*", text):
                start, end = match.span()
                if any(start < end2 and end > start2 for start2, end2 in occupied):
                    continue
                word = text[start:end]
                folded_word = _fold(word)
                if len(folded_word) < 5:
                    continue
                candidates = [
                    (score, normalized, entity_type)
                    for term, normalized, entity_type in self._terms
                    if re.search(r"[A-Za-zÀ-ÖØ-öø-ÿ]", term)
                    for score in [ratio(folded_word, term)]
                    if score >= self.fuzzy_threshold
                ]
                if candidates:
                    score, normalized, entity_type = max(candidates, key=lambda item: item[0])
                    results.append(
                        Entity(
                            type=entity_type,
                            text=word,
                            normalized=normalized,
                            span=(start, end),
                        )
                    )
                    occupied.append((start, end))

        results.sort(key=lambda entity: entity.span)
        return results
