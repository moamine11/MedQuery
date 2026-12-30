"""Unicode-aware tokenization shared by the multilingual BM25 index."""

from __future__ import annotations

import re
import unicodedata

_TOKEN_RE = re.compile(r"[^\w]+", flags=re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Normalize and tokenize text without removing accents or transliterating.

    Arabic combining marks are removed so that optional vowel marks do not
    prevent otherwise identical Arabic terms from matching. Latin accents are
    retained; multilingual semantic matching is handled by dense retrieval.
    """
    if not isinstance(text, str) or not text:
        return []
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = "".join(
        char for char in normalized
        if not (unicodedata.category(char) == "Mn" and "ARABIC" in unicodedata.name(char, ""))
    )
    return [token for token in _TOKEN_RE.split(normalized) if token]
