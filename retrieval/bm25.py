"""A small, dependency-free Okapi BM25 implementation for MedQuery passages."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Iterable, Mapping

from .filters import RetrievalFilters, filter_passages
from .text import tokenize


class BM25Index:
    """In-memory BM25 index over passage dictionaries.

    Passage dictionaries must contain `chunk_id` and `retrieval_text`. The
    index statistics are computed over the full corpus; optional metadata
    filters are applied at query time so different filters share one index.
    """

    def __init__(self, passages: Iterable[Mapping[str, Any]], *, k1: float = 1.5, b: float = 0.75):
        if k1 <= 0:
            raise ValueError("k1 must be positive")
        if not 0.0 <= b <= 1.0:
            raise ValueError("b must be between 0 and 1")

        self.passages = [dict(p) for p in passages]
        if len({str(p.get("chunk_id")) for p in self.passages}) != len(self.passages):
            raise ValueError("Corpus contains duplicate chunk_id values")
        self.k1 = float(k1)
        self.b = float(b)
        self.tokens = [tokenize(p.get("retrieval_text", "")) for p in self.passages]
        self.term_frequencies = [Counter(tokens) for tokens in self.tokens]
        self.document_lengths = [len(tokens) for tokens in self.tokens]
        self.average_document_length = (
            sum(self.document_lengths) / len(self.document_lengths) if self.document_lengths else 0.0
        )
        document_frequency: Counter[str] = Counter()
        for frequencies in self.term_frequencies:
            document_frequency.update(frequencies.keys())
        self.document_frequency = document_frequency
        self.document_count = len(self.passages)
        self.idf = {
            term: math.log(1.0 + (self.document_count - df + 0.5) / (df + 0.5))
            for term, df in document_frequency.items()
        }

    def search(
        self,
        query: str,
        *,
        top_k: int = 10,
        filters: RetrievalFilters | None = None,
    ) -> list[dict[str, Any]]:
        if top_k < 1:
            raise ValueError("top_k must be >= 1")
        query_terms = tokenize(query)
        if not query_terms or not self.passages:
            return []

        eligible = filter_passages(self.passages, filters)
        eligible_ids = {str(p["chunk_id"]) for p in eligible}
        scored: list[tuple[float, int, dict[str, Any]]] = []
        avgdl = self.average_document_length or 1.0

        for index, (passage, frequencies, length) in enumerate(
            zip(self.passages, self.term_frequencies, self.document_lengths)
        ):
            if str(passage["chunk_id"]) not in eligible_ids:
                continue
            score = 0.0
            norm = self.k1 * (1.0 - self.b + self.b * length / avgdl)
            for term in query_terms:
                tf = frequencies.get(term, 0)
                if not tf:
                    continue
                score += self.idf.get(term, 0.0) * (tf * (self.k1 + 1.0)) / (tf + norm)
            if score > 0.0:
                item = dict(passage)
                item.update({
                    "retrieval_method": "bm25",
                    "bm25_score": float(score),
                    "score": float(score),
                })
                scored.append((score, index, item))

        scored.sort(key=lambda row: (-row[0], row[1], str(row[2].get("chunk_id", ""))))
        results = [row[2] for row in scored[:top_k]]
        for rank, item in enumerate(results, start=1):
            item["rank"] = rank
        return results
