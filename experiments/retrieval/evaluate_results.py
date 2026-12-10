"""Compute retrieval metrics from MedQuery benchmark and saved results.

Metrics are macro-averaged per query for each retrieval method.
This script uses only Python's standard library.
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "experiments" / "retrieval" / "benchmark.jsonl"
RESULTS = ROOT / "experiments" / "retrieval" / "results" / "multilingual_results.json"
OUTPUT_DIR = ROOT / "experiments" / "retrieval" / "results"
K = 5


def load_benchmark():
    queries = {}
    with BENCHMARK.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                queries[row["query_id"]] = row
    return queries


def metrics_for(result, relevant_ids, k=5):
    ranked = result.get("results", [])[:k]
    retrieved_ids = [str(row.get("chunk_id", "")) for row in ranked]
    relevant = {str(x) for x in relevant_ids}
    hits = [doc_id for doc_id in retrieved_ids if doc_id in relevant]
    precision = len(set(hits)) / k
    recall = len(set(hits)) / len(relevant) if relevant else None
    reciprocal_rank = 0.0
    for rank, doc_id in enumerate(retrieved_ids, start=1):
        if doc_id in relevant:
            reciprocal_rank = 1.0 / rank
            break
    return precision, recall, reciprocal_rank


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def main():
    if not BENCHMARK.exists():
        raise FileNotFoundError(BENCHMARK)
    if not RESULTS.exists():
        raise FileNotFoundError(f"Run run_multilingual.py first: {RESULTS}")

    queries = load_benchmark()
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    per_run = []
    grouped = defaultdict(list)

    for result in results:
        query_id = result.get("query_id")
        query = queries.get(query_id)
        if query is None:
            continue
        relevant_ids = query.get("relevant_chunk_ids", [])
        if not relevant_ids:
            continue
        p, r, mrr = metrics_for(result, relevant_ids, K)
        row = {
            "query_id": query_id,
            "query_language": query.get("language"),
            "method": result.get("method"),
            "precision_at_5": p,
            "recall_at_5": r,
            "mrr": mrr,
            "latency_seconds": result.get("latency_seconds"),
            "judgement_status": query.get("judgement_status", "unspecified"),
        }
        per_run.append(row)
        grouped[row["method"]].append(row)

    if not per_run:
        raise RuntimeError("No benchmark results matched queries with relevance labels.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    detail_path = OUTPUT_DIR / "evaluation_per_query.csv"
    summary_path = OUTPUT_DIR / "evaluation_summary.csv"

    with detail_path.open("w", encoding="utf-8-sig", newline="") as f:
        fields = list(per_run[0].keys())
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(per_run)

    summary = []
    for method, rows in sorted(grouped.items()):
        summary.append({
            "method": method,
            "queries_evaluated": len(rows),
            "precision_at_5": mean([x["precision_at_5"] for x in rows]),
            "recall_at_5": mean([x["recall_at_5"] for x in rows]),
            "mrr": mean([x["mrr"] for x in rows]),
            "mean_latency_seconds": mean([x["latency_seconds"] for x in rows]),
            "judgement_status": "provisional_seed_labels",
        })

    with summary_path.open("w", encoding="utf-8-sig", newline="") as f:
        fields = list(summary[0].keys())
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(summary)

    print(f"Evaluated runs: {len(per_run)}")
    print(f"Queries in benchmark: {len(queries)}")
    print("\nMacro-averaged metrics (provisional seed qrels):")
    for row in summary:
        print(
            f"{row['method']:18s} "
            f"P@5={row['precision_at_5']:.3f} "
            f"R@5={row['recall_at_5']:.3f} "
            f"MRR={row['mrr']:.3f} "
            f"latency={row['mean_latency_seconds']:.2f}s"
        )
    print(f"\nSaved: {detail_path}")
    print(f"Saved: {summary_path}")
    print("WARNING: relevance labels are provisional seed judgments, not an exhaustive gold standard.")


if __name__ == "__main__":
    main()
