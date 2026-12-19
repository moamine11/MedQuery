import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


HERE = Path(__file__).resolve().parents[1] / "local" / "non_table_experiment"
DEFAULT_GOLD = HERE / "reading_order_gold_template.csv"
DEFAULT_ALIGNMENT = HERE / "reading_order_alignment_template.csv"
DEFAULT_PREDICTIONS = HERE / "reading_order_layout_unverified.jsonl"

NUMBER_PATTERN = r"\d+(?:[.,]\d+|[ \u00a0]\d{3})*"
NUMBER_RE = re.compile(NUMBER_PATTERN)
NUMBER_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9])" + NUMBER_PATTERN + r"\s*"
    r"(?:mg/ml|g/ml|mmol|meq|mcg|µg|μg|kg|mg|ml|ui|iu|cm|mm|g|l|mol|%)"
    r"(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def pairwise_accuracy(order_by_id, gold_by_id):
    ids = sorted(set(order_by_id) & set(gold_by_id))
    correct = 0
    comparable = 0
    for left_index, left in enumerate(ids):
        for right in ids[left_index + 1:]:
            gold_delta = gold_by_id[left] - gold_by_id[right]
            predicted_delta = order_by_id[left] - order_by_id[right]
            if not gold_delta or not predicted_delta:
                continue
            comparable += 1
            if (gold_delta < 0) == (predicted_delta < 0):
                correct += 1
    return {
        "comparable_pairs": comparable,
        "correct_pairs": correct,
        "pairwise_order_accuracy": correct / comparable if comparable else None,
    }


def token_recall(expected, actual):
    expected_counts = Counter(expected)
    actual_counts = Counter(actual)
    total = sum(expected_counts.values())
    matched = sum(min(count, actual_counts[token]) for token, count in expected_counts.items())
    missing = list((expected_counts - actual_counts).elements())
    extra = list((actual_counts - expected_counts).elements())
    return {
        "expected_count": total,
        "matched_count": matched,
        "recall": matched / total if total else None,
        "missing": missing,
        "extra": extra,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate reviewed Docling order against manually typed block order."
    )
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    parser.add_argument("--alignment", type=Path, default=DEFAULT_ALIGNMENT)
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument("--output", type=Path, default=HERE / "reading_order_metrics.json")
    args = parser.parse_args()

    gold_rows = read_csv(args.gold)
    alignment_rows = read_csv(args.alignment)
    predictions = {row["page_id"]: row for row in read_jsonl(args.predictions)}
    gold_by_page = defaultdict(dict)
    original_by_page = defaultdict(dict)
    for row in gold_rows:
        if not str(row.get("gold_order") or "").strip():
            continue
        page_id = row["page_id"]
        block_id = row["block_id"]
        gold_by_page[page_id][block_id] = int(row["gold_order"])
        original_by_page[page_id][block_id] = int(row["original_order"])

    predicted_by_page = defaultdict(dict)
    for row in alignment_rows:
        block_id = str(row.get("confirmed_original_block_id") or "").strip()
        if not block_id:
            continue
        predicted_by_page[row["page_id"]][block_id] = int(row["layout_order_index"])

    page_metrics = {}
    for page_id, gold_order in gold_by_page.items():
        original_order = original_by_page[page_id]
        layout_order = predicted_by_page[page_id]
        record = predictions[page_id]
        original_text = record.get("original_text", "")
        layout_text = record.get("text", "")
        numeric = token_recall(NUMBER_RE.findall(original_text), NUMBER_RE.findall(layout_text))
        units = token_recall(
            [re.sub(r"\s+", "", value).casefold() for value in NUMBER_UNIT_RE.findall(original_text)],
            [re.sub(r"\s+", "", value).casefold() for value in NUMBER_UNIT_RE.findall(layout_text)],
        )
        page_metrics[page_id] = {
            "asset_sha256": record["asset_sha256"],
            "physical_page": record["physical_page"],
            "status": record.get("status", "unverified"),
            "retrieval_eligible": record.get("retrieval_eligible", False),
            "gold_blocks": len(gold_order),
            "mapped_layout_blocks": len(layout_order),
            "original_vs_gold": pairwise_accuracy(original_order, gold_order),
            "layout_vs_gold": pairwise_accuracy(layout_order, gold_order),
            "digit_token_preservation": numeric,
            "number_unit_token_preservation": units,
        }

    result = {
        "gold_rows_filled": sum(bool(str(row.get("gold_order") or "").strip()) for row in gold_rows),
        "unverified_outputs_used_only_for_evaluation": True,
        "page_metrics": page_metrics,
        "limitations": [
            "Layout-to-original block matches require human confirmation in the alignment CSV.",
            "Pairwise scores include only blocks with a manually entered gold order and confirmed mapping.",
            "Digit and unit preservation compares output to stored original extracted text, not an independently transcribed truth.",
        ],
    }
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
