"""Source-grounded retrieval benchmark metrics and runner."""

from __future__ import annotations

import json
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence


def _ids(results: Sequence[Any]) -> list[str]:
    output = []
    for item in results:
        value = item.get("chunk_id") if isinstance(item, Mapping) else item
        if value is not None:
            output.append(str(value))
    return output


def precision_at_k(results: Sequence[Any], relevant_ids: Iterable[Any], k: int) -> float:
    if k < 1:
        raise ValueError("k must be >= 1")
    relevant = {str(value) for value in relevant_ids}
    ranked = _ids(results)[:k]
    return sum(item in relevant for item in ranked) / k


def recall_at_k(results: Sequence[Any], relevant_ids: Iterable[Any], k: int) -> float:
    if k < 1:
        raise ValueError("k must be >= 1")
    relevant = {str(value) for value in relevant_ids}
    if not relevant:
        return 0.0
    ranked = _ids(results)[:k]
    return len(set(ranked) & relevant) / len(relevant)


def reciprocal_rank(results: Sequence[Any], relevant_ids: Iterable[Any]) -> float:
    relevant = {str(value) for value in relevant_ids}
    for rank, chunk_id in enumerate(_ids(results), start=1):
        if chunk_id in relevant:
            return 1.0 / rank
    return 0.0


def load_benchmark_jsonl(path: str | Path) -> list[dict[str, Any]]:
    cases = []
    with Path(path).open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            item = json.loads(line)
            if not item.get("query_id") or not item.get("query"):
                raise ValueError(f"Line {line_number}: query_id and query are required")
            if not item.get("relevant_chunk_ids"):
                raise ValueError(f"Line {line_number}: relevant_chunk_ids must be manually annotated")
            cases.append(item)
    return cases


def evaluate(
    cases: Sequence[Mapping[str, Any]],
    search_fn: Callable[[Mapping[str, Any]], Sequence[Any]],
    *,
    ks: Sequence[int] = (5, 10),
) -> dict[str, Any]:
    """Run a deterministic fixed query set and report macro metrics by language."""
    if not cases:
        raise ValueError("Benchmark contains no cases")
    if not ks or any(k < 1 for k in ks):
        raise ValueError("ks must contain positive integers")

    rows = []
    by_language: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        start = time.perf_counter()
        results = list(search_fn(case))
        latency_ms = (time.perf_counter() - start) * 1000.0
        relevant = case["relevant_chunk_ids"]
        row: dict[str, Any] = {
            "query_id": case["query_id"],
            "language": case.get("language", "unknown"),
            "latency_ms": latency_ms,
            "mrr": reciprocal_rank(results, relevant),
            "retrieved_chunk_ids": _ids(results),
        }
        for k in ks:
            row[f"precision@{k}"] = precision_at_k(results, relevant, k)
            row[f"recall@{k}"] = recall_at_k(results, relevant, k)
        rows.append(row)
        by_language[str(row["language"])].append(row)

    def percentile(values: Sequence[float], fraction: float) -> float:
        ordered = sorted(values)
        if not ordered:
            return 0.0
        position = max(0, min(len(ordered) - 1, int(round((len(ordered) - 1) * fraction))))
        return float(ordered[position])

    def summarize(group: Sequence[Mapping[str, Any]]) -> dict[str, float]:
        latency_values = [float(row["latency_ms"]) for row in group]
        keys = ["mrr"] + [f"{metric}@{k}" for k in ks for metric in ("precision", "recall")]
        summary = {
            key: round(statistics.mean(float(row[key]) for row in group), 6)
            for key in keys
        }
        summary["latency_mean_ms"] = round(statistics.mean(latency_values), 3)
        summary["latency_median_ms"] = round(statistics.median(latency_values), 3)
        summary["latency_p95_ms"] = round(percentile(latency_values, 0.95), 3)
        return summary

    return {
        "query_count": len(rows),
        "summary": summarize(rows),
        "by_language": {language: summarize(group) for language, group in sorted(by_language.items())},
        "per_query": rows,
    }


def write_json_report(report: Mapping[str, Any], path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def write_per_query_csv(report: Mapping[str, Any], path: str | Path) -> None:
    import csv

    rows = list(report.get("per_query", []))
    if not rows:
        raise ValueError("Report has no per-query rows")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [key for key in rows[0] if key != "retrieved_chunk_ids"]
    with target.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def calibrate_threshold(
    scored_labels: Sequence[tuple[float, bool]],
    *,
    minimum_precision: float = 0.90,
) -> dict[str, float]:
    """Choose a raw-score threshold on development judgments.

    Among thresholds that achieve `minimum_precision`, choose the one with
    highest recall; break ties by higher precision, then higher threshold.
    This threshold must be frozen before final test evaluation.
    """
    if not 0.0 < minimum_precision <= 1.0:
        raise ValueError("minimum_precision must be in (0, 1]")
    if not scored_labels:
        raise ValueError("No scored development judgments supplied")
    relevant_total = sum(bool(label) for _score, label in scored_labels)
    if relevant_total == 0:
        raise ValueError("Development judgments contain no relevant passages")

    thresholds = sorted({float(score) for score, _label in scored_labels}, reverse=True)
    candidates = []
    for threshold in thresholds:
        accepted = [(score, label) for score, label in scored_labels if float(score) >= threshold]
        true_positive = sum(bool(label) for _score, label in accepted)
        precision = true_positive / len(accepted) if accepted else 0.0
        recall = true_positive / relevant_total
        if precision >= minimum_precision:
            candidates.append((recall, precision, threshold, len(accepted)))
    if not candidates:
        raise ValueError(
            f"No development threshold achieved minimum_precision={minimum_precision:.3f}; "
            "review labels/model or choose a justified lower target."
        )
    recall, precision, threshold, accepted_count = max(candidates, key=lambda row: (row[0], row[1], row[2]))
    return {
        "threshold": threshold,
        "development_precision": precision,
        "development_recall": recall,
        "accepted_count": float(accepted_count),
        "minimum_precision_target": minimum_precision,
    }
