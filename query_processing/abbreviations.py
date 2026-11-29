"""Conservative abbreviation expansion and ambiguity reporting."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .models import Ambiguity


ABBREVIATION_DATA = Path(__file__).with_name("data") / "abbreviations.json"


def load_abbreviations(path: str | Path | None = None) -> dict[str, list[str]]:
    """Load editable abbreviation mappings."""

    source = Path(path) if path is not None else ABBREVIATION_DATA
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Abbreviation lexicon must contain a JSON object")
    return data


def expand_abbreviations(
    text: str,
    mappings: dict[str, list[str]] | None = None,
) -> tuple[str, list[Ambiguity]]:
    """Expand only unambiguous abbreviations and retain the original text."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")

    lexicon = mappings if mappings is not None else load_abbreviations()
    ambiguities: list[Ambiguity] = []

    for abbreviation, expansions in lexicon.items():
        pattern = rf"(?<![A-Za-zÀ-ÖØ-öø-ÿ]){re.escape(abbreviation)}(?![A-Za-zÀ-ÖØ-öø-ÿ])"
        for match in re.finditer(pattern, text, re.IGNORECASE):
            if len(expansions) == 1 and not expansions[0].startswith("multiple_"):
                expanded = expansions[0]
            else:
                ambiguities.append(
                    Ambiguity(
                        term=text[match.start():match.end()],
                        reason="Ambiguous abbreviation; multiple meanings are possible",
                        span=match.span(),
                    )
                )

    return text, ambiguities


def build_expanded_text(
    text: str,
    mappings: dict[str, list[str]] | None = None,
) -> str:
    """Add unambiguous expansion beside each abbreviation."""

    lexicon = mappings if mappings is not None else load_abbreviations()
    expanded = text
    for abbreviation, expansions in lexicon.items():
        if len(expansions) != 1:
            continue
        pattern = rf"(?<![A-Za-zÀ-ÖØ-öø-ÿ]){re.escape(abbreviation)}(?![A-Za-zÀ-ÖØ-öø-ÿ])"
        expanded = re.sub(
            pattern,
            lambda match: (
                f"{match.group(0)} ({expansions[0]})"
            ),
            expanded,
            flags=re.IGNORECASE,
        )
    return expanded
