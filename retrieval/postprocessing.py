"""Deduplication, evidence thresholds, and safe adjacent-context expansion."""

from __future__ import annotations

import math
from typing import Any, Callable, Iterable, Mapping


def deduplicate_passages(passages: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Keep the first (highest-ranked) occurrence of each chunk_id."""
    seen: set[str] = set()
    output: list[dict[str, Any]] = []
    for source in passages:
        item = dict(source)
        chunk_id = item.get("chunk_id")
        if chunk_id is None:
            raise ValueError("Every passage must contain chunk_id")
        key = str(chunk_id)
        if key not in seen:
            seen.add(key)
            output.append(item)
    return output


def apply_evidence_threshold(
    passages: Iterable[Mapping[str, Any]],
    *,
    minimum_score: float,
    score_field: str = "reranker_score",
) -> tuple[list[dict[str, Any]], bool]:
    """Apply a threshold calibrated on a development set, not guessed ad hoc."""
    threshold = float(minimum_score)
    if not math.isfinite(threshold):
        raise ValueError("minimum_score must be a finite number")

    accepted: list[dict[str, Any]] = []
    for source in passages:
        value = source.get(score_field)
        if value is None:
            continue
        score = float(value)
        if math.isfinite(score) and score >= threshold:
            accepted.append(dict(source))
    return accepted, not bool(accepted)


def expand_adjacent_accepted(
    selected: Iterable[Mapping[str, Any]],
    candidate_pool: Iterable[Mapping[str, Any]],
    *,
    max_neighbors: int = 1,
    acceptance: Callable[[Mapping[str, Any]], bool] | None = None,
    require_same_section: bool = False,
) -> list[dict[str, Any]]:
    """Add only explicitly accepted neighbors from the same extraction/section.

    Missing extraction IDs, ordinals, or section IDs are not treated as matching
    values. This prevents unrelated records with NULL metadata from becoming
    artificial neighbors.
    """
    if max_neighbors < 1:
        raise ValueError("max_neighbors must be >= 1")
    if acceptance is None:
        raise ValueError("Provide an acceptance callback for adjacent passages")

    selected_rows = deduplicate_passages(selected)
    selected_ids = {str(row["chunk_id"]) for row in selected_rows}

    pool_by_stream: dict[Any, list[dict[str, Any]]] = {}
    for source in candidate_pool:
        row = dict(source)
        stream_id = row.get("extraction_id")
        ordinal = row.get("ordinal")
        if stream_id is None or ordinal is None:
            continue
        try:
            row["ordinal"] = int(ordinal)
        except (TypeError, ValueError):
            continue
        pool_by_stream.setdefault(stream_id, []).append(row)

    for rows in pool_by_stream.values():
        rows.sort(key=lambda row: row["ordinal"])

    additions: list[dict[str, Any]] = []
    for parent in selected_rows:
        stream_id = parent.get("extraction_id")
        ordinal = parent.get("ordinal")
        if stream_id is None or ordinal is None:
            continue
        try:
            ordinal = int(ordinal)
        except (TypeError, ValueError):
            continue

        parent_section = parent.get("section_id")
        if require_same_section and parent_section is None:
            continue

        for neighbor in pool_by_stream.get(stream_id, []):
            difference = abs(neighbor["ordinal"] - ordinal)
            if difference == 0 or difference > max_neighbors:
                continue
            neighbor_section = neighbor.get("section_id")
            # When both section IDs are available, never cross a boundary.
            # Callers can require section metadata explicitly with the flag.
            if (
                parent_section is not None
                and neighbor_section is not None
                and neighbor_section != parent_section
            ):
                continue
            if require_same_section and neighbor_section != parent_section:
                continue

            neighbor_id = str(neighbor.get("chunk_id"))
            if neighbor_id == "None" or neighbor_id in selected_ids:
                continue
            if not acceptance(neighbor):
                continue

            item = dict(neighbor)
            item["context_only"] = True
            item["context_parent_chunk_id"] = parent["chunk_id"]
            additions.append(item)
            selected_ids.add(neighbor_id)

    return selected_rows + additions
