"""Deterministic Reciprocal Rank Fusion (RRF)."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence


def reciprocal_rank_fusion(
    rankings: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    k: int = 60,
    top_k: int = 20,
) -> list[dict[str, Any]]:
    """Fuse ranked result lists using RRF, deduplicating by `chunk_id`.

    Input list order is the rank (1-based). If a chunk appears more than once
    within one input list, only its first occurrence contributes. Stable tie
    breaking uses the best source rank and then the string form of chunk_id.
    """
    if k < 1:
        raise ValueError("RRF k must be >= 1")
    if top_k < 1:
        raise ValueError("top_k must be >= 1")

    fused: dict[str, dict[str, Any]] = {}
    seen_by_source: dict[str, set[str]] = {}

    for source_name, rows in rankings.items():
        seen: set[str] = set()
        seen_by_source[source_name] = seen
        for rank, source_row in enumerate(rows, start=1):
            chunk_id = source_row.get("chunk_id")
            if chunk_id is None:
                raise ValueError(f"Result from {source_name!r} has no chunk_id")
            key = str(chunk_id)
            if key in seen:
                continue
            seen.add(key)

            if key not in fused:
                fused[key] = {
                    **dict(source_row),
                    "chunk_id": chunk_id,
                    "rrf_score": 0.0,
                    "source_ranks": {},
                    "retrieval_methods": [],
                }
            entry = fused[key]
            entry["rrf_score"] += 1.0 / (k + rank)
            entry["source_ranks"][source_name] = rank
            entry["retrieval_methods"].append(source_name)
            # Preserve useful metadata from the first result, but fill gaps
            # from the next system when available.
            for field, value in source_row.items():
                if entry.get(field) is None and value is not None:
                    entry[field] = value

    ordered = sorted(
        fused.values(),
        key=lambda item: (
            -float(item["rrf_score"]),
            min(item["source_ranks"].values()),
            str(item["chunk_id"]),
        ),
    )[:top_k]
    for rank, item in enumerate(ordered, start=1):
        item["rank"] = rank
        item["retrieval_method"] = "hybrid_rrf"
        item["score"] = float(item["rrf_score"])
    return ordered
