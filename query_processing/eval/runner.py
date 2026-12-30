"""Offline evaluation runner for query_processing.

This draft runner uses only labeled JSONL data and the query-processing package.
It never imports or connects to the database or retrieval implementation.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Iterable

from query_processing import (
    ProcessedQuery,
    Turn,
    get_retrieval_query_variants,
    process_query,
)


ROOT = Path(__file__).resolve().parent
DATASET_PATH = ROOT / "dataset.jsonl"
RESULTS_PATH = ROOT.parent / "eval" / "results.md"


def load_dataset(path: Path = DATASET_PATH) -> list[dict]:
    """Load and validate the labeled JSONL draft dataset."""

    rows: list[dict] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            required = {
                "query",
                "expected_language",
                "expected_intent",
                "expected_entities",
                "protected_terms",
            }
            missing = required.difference(row)
            if missing:
                raise ValueError(
                    f"{path.name}:{line_number} missing fields: {sorted(missing)}"
                )
            row["_line"] = line_number
            rows.append(row)
    return rows


def _macro_f1(
    labels: Iterable[str],
    predicted: list[str],
    expected: list[str],
) -> dict[str, float]:
    """Calculate macro-average precision, recall and F1 from labels."""

    label_list = list(labels)
    scores: dict[str, float] = {}
    for label in label_list:
        tp = sum(p == label and e == label for p, e in zip(predicted, expected))
        fp = sum(p == label and e != label for p, e in zip(predicted, expected))
        fn = sum(p != label and e == label for p, e in zip(predicted, expected))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall
            else 0.0
        )
        scores[label] = f1
    return scores


def _contains(text: str, term: str) -> bool:
    return term.casefold() in text.casefold()


def _protected_preserved(row: dict, result: ProcessedQuery) -> bool:
    """Check protected terms and detected negation cues in every search query."""

    if not result.search_queries:
        return False

    terms = [str(term) for term in row.get("protected_terms", [])]
    terms.extend(negation.term for negation in result.negations)
    for search in result.search_queries:
        for term in terms:
            if not term or not _contains(search.text, term):
                return False
    return True


def _followup_ok(row: dict, result: ProcessedQuery) -> bool:
    """Check a follow-up result against its must-have constraint."""

    if "history" not in row:
        return True

    must_have = row.get("expected_must_have")
    if row.get("ambiguity"):
        return bool(result.needs_clarification and not result.resolved_from_history)
    if not result.is_followup or not result.resolved_from_history:
        return False
    if not must_have:
        return True

    entity_names = {entity.normalized.casefold() for entity in result.entities}
    population = result.filters.population
    population_names = {
        "pregnancy" if population.pregnancy else "",
        "pediatric" if population.pediatric else "",
        "elderly" if population.elderly else "",
        "adult" if population.sex is not None else "",
    }
    must_have_folded = must_have.casefold()
    return (
        must_have_folded in entity_names
        or must_have_folded in population_names
        or must_have_folded in result.normalized.casefold()
    )


def _build_history(history: list[str] | None) -> list[Turn]:
    turns: list[Turn] = []
    for text in history or []:
        previous = process_query(text, turns)
        turns.append(Turn(role="user", text=text, processed=previous))
    return turns


def run_evaluation(dataset_path: Path = DATASET_PATH) -> dict:
    """Run all draft labels and return aggregate metrics and failures."""

    rows = load_dataset(dataset_path)
    language_expected: list[str] = []
    language_predicted: list[str] = []
    intent_expected: list[str] = []
    intent_predicted: list[str] = []

    entity_tp = 0
    entity_fp = 0
    entity_fn = 0
    protected_ok = 0
    followup_total = 0
    followup_ok = 0
    failures: list[dict] = []
    samples: list[dict] = []

    for row in rows:
        history = _build_history(row.get("history"))
        result = process_query(row["query"], history)

        language_expected.append(row["expected_language"])
        language_predicted.append(result.language)
        intent_expected.append(row["expected_intent"])
        intent_predicted.append(result.intent)

        expected_entities = {
            str(entity).casefold() for entity in row["expected_entities"]
        }
        predicted_entities = {
            entity.normalized.casefold() for entity in result.entities
        }
        entity_tp += len(expected_entities & predicted_entities)
        entity_fp += len(predicted_entities - expected_entities)
        entity_fn += len(expected_entities - predicted_entities)

        preservation = _protected_preserved(row, result)
        protected_ok += int(preservation)

        is_followup_row = "history" in row
        followup_pass = True
        if is_followup_row:
            followup_total += 1
            followup_pass = _followup_ok(row, result)
            followup_ok += int(followup_pass)

        row_failures: list[str] = []
        if result.language != row["expected_language"]:
            row_failures.append("language")
        if result.intent != row["expected_intent"]:
            row_failures.append("intent")
        if not preservation:
            row_failures.append("protected_terms")
        if is_followup_row and not followup_pass:
            row_failures.append("followup")

        if row_failures:
            failures.append(
                {
                    "line": row["_line"],
                    "query": row["query"],
                    "failures": row_failures,
                    "predicted_language": result.language,
                    "predicted_intent": result.intent,
                    "predicted_entities": sorted(predicted_entities),
                }
            )

        if len(samples) < 25:
            comparison = get_retrieval_query_variants(result)
            samples.append(
                {
                    "line": row["_line"],
                    "original": row["query"],
                    "rewritten": comparison["rewritten"],
                    "manual_note": "Draft - require clinical meaning review",
                }
            )

    language_correct = sum(
        predicted == expected
        for predicted, expected in zip(language_predicted, language_expected)
    )
    intent_correct = sum(
        predicted == expected
        for predicted, expected in zip(intent_predicted, intent_expected)
    )
    entity_precision = (
        entity_tp / (entity_tp + entity_fp) if entity_tp + entity_fp else 0.0
    )
    entity_recall = (
        entity_tp / (entity_tp + entity_fn) if entity_tp + entity_fn else 0.0
    )

    intent_labels = sorted(set(intent_expected) | set(intent_predicted))
    f1_scores = _macro_f1(intent_labels, intent_predicted, intent_expected)

    return {
        "row_count": len(rows),
        "language_accuracy": language_correct / len(rows) if rows else 0.0,
        "intent_accuracy": intent_correct / len(rows) if rows else 0.0,
        "intent_macro_f1": sum(f1_scores.values()) / len(f1_scores)
        if f1_scores
        else 0.0,
        "intent_f1_by_label": f1_scores,
        "entity_precision": entity_precision,
        "entity_recall": entity_recall,
        "protected_term_preservation_rate": protected_ok / len(rows) if rows else 0.0,
        "followup_resolution_accuracy": (
            followup_ok / followup_total if followup_total else 0.0
        ),
        "followup_total": followup_total,
        "failures": failures,
        "samples": samples,
        "language_counts": dict(Counter(row["expected_language"] for row in rows)),
    }


def _format_percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def write_results(
    metrics: dict,
    path: Path = RESULTS_PATH,
) -> None:
    """Write a draft Markdown report and manual-review sample sheet."""

    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Query Processing Evaluation - Draft",
        "",
        "> This file is generated by the offline draft evaluation runner.",
        "> Labels and numbers are not clinical validation and have not yet been",
        "> fully reviewed by a teammate.",
        "",
        "## Dataset",
        "",
        f"- Rows: **{metrics['row_count']}**",
        f"- Language counts: `{metrics['language_counts']}`",
        f"- Follow-up rows: **{metrics['followup_total']}**",
        "",
        "## Aggregate metrics",
        "",
        "| Metric | Result |",
        "|---|---:|",
        f"| Language accuracy | {_format_percent(metrics['language_accuracy'])} |",
        f"| Intent accuracy | {_format_percent(metrics['intent_accuracy'])} |",
        f"| Intent macro-F1 | {_format_percent(metrics['intent_macro_f1'])} |",
        f"| Entity precision | {_format_percent(metrics['entity_precision'])} |",
        f"| Entity recall | {_format_percent(metrics['entity_recall'])} |",
        f"| Protected-term/negation preservation | {_format_percent(metrics['protected_term_preservation_rate'])} |",
        f"| Follow-up resolution accuracy | {_format_percent(metrics['followup_resolution_accuracy'])} |",
        "",
        "### Intent F1 by label",
        "",
        "| Label | F1 |",
        "|---|---:|",
    ]
    for label, score in sorted(metrics["intent_f1_by_label"].items()):
        lines.append(f"| {label} | {_format_percent(score)} |")

    lines.extend(["", "## Failure table", "", "| Line | Query | Failure(s) | Predicted |", "|---:|---|---|---|"])
    for failure in metrics["failures"][:100]:
        query = failure["query"].replace("|", "\\|").replace("\n", " ")
        predicted = f"{failure['predicted_language']} / {failure['predicted_intent']}"
        lines.append(
            f"| {failure['line']} | {query} | {', '.join(failure['failures'])} | {predicted} |"
        )
    if not metrics["failures"]:
        lines.append("| - | - | None | - |")

    lines.extend([
        "",
        "## Manual clinical meaning review sheet",
        "",
        "| Line | Original | Rewritten variants | Reviewer note |",
        "|---:|---|---|---|",
    ])
    for sample in metrics["samples"]:
        original = sample["original"].replace("|", "\\|")
        rewritten = "<br>".join(
            variant.replace("|", "\\|")
            for variant in sample["rewritten"]
        ) or "-"
        lines.append(
            f"| {sample['line']} | {original} | {rewritten} | {sample['manual_note']} |"
        )

    lines.extend([
        "",
        "## Retrieval comparison hook",
        "",
        "Douaa's retrieval evaluator can call:",
        "",
        "```python",
        "from query_processing import process_query, get_retrieval_query_variants",
        "",
        "processed = process_query(query)",
        "comparison = get_retrieval_query_variants(processed)",
        "# comparison['original'], ['rewritten'], ['all']",
        "```",
        "",
        "The hook is independent of PostgreSQL and pgvector.",
        "",
    ])
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    metrics = run_evaluation()
    write_results(metrics)
    print(json.dumps({
        key: value
        for key, value in metrics.items()
        if key not in ("failures", "samples", "intent_f1_by_label")
    }, ensure_ascii=False, indent=2))
    print(f"Wrote {RESULTS_PATH}")


if __name__ == "__main__":
    main()
