r"""MedQuery Task 03 final validation runner.

Runs reproducible checks and saves a human-readable report plus raw logs under:
    experiments/retrieval/results/final_validation/

This script does NOT rerun the expensive multilingual retrieval models. It checks
that the existing benchmark artifacts are complete and recalculates metrics from
the saved results. Database checks are read-only.

Recommended invocation from the repository root:
    .\.venv\Scripts\python.exe experiments\retrieval\run_task03_final_validation.py
"""

from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
import traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "experiments" / "retrieval" / "results" / "final_validation"
BENCHMARK_PATH = ROOT / "experiments" / "retrieval" / "benchmark.jsonl"
RESULTS_JSON = ROOT / "experiments" / "retrieval" / "results" / "multilingual_results.json"
RESULTS_CSV = ROOT / "experiments" / "retrieval" / "results" / "multilingual_results.csv"
EVALUATOR = ROOT / "experiments" / "retrieval" / "evaluate_results.py"
EXPECTED_METHODS = {"BM25", "DENSE", "HYBRID", "HYBRID_RERANKED"}


def load_env_file() -> None:
    """Load local .env values without overriding variables already set by caller."""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)
        if key == "POSTGRES_PASSWORD":
            os.environ.setdefault("PGPASSWORD", value)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_command(name: str, command: list[str], log_name: str) -> dict[str, Any]:
    """Run a command, save combined stdout/stderr, and return its status."""
    started = datetime.now(timezone.utc)
    try:
        proc = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        output = (proc.stdout or "")
        if proc.stderr:
            output += "\n[stderr]\n" + proc.stderr
        write_text(OUTPUT_DIR / log_name, output)
        return {
            "name": name,
            "status": "PASS" if proc.returncode == 0 else "FAIL",
            "return_code": proc.returncode,
            "started_utc": started.isoformat(),
            "command": command,
            "log": log_name,
            "output": output,
        }
    except Exception as exc:  # preserve a report even when a subprocess cannot start
        output = f"Could not run command: {exc}\n{traceback.format_exc()}"
        write_text(OUTPUT_DIR / log_name, output)
        return {
            "name": name,
            "status": "FAIL",
            "return_code": None,
            "started_utc": started.isoformat(),
            "command": command,
            "log": log_name,
            "output": output,
        }


def load_benchmark() -> list[dict[str, Any]]:
    if not BENCHMARK_PATH.exists():
        raise FileNotFoundError(f"Missing benchmark: {BENCHMARK_PATH}")
    rows: list[dict[str, Any]] = []
    with BENCHMARK_PATH.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid benchmark JSON on line {line_no}: {exc}") from exc
            for required in ("query_id", "language", "query"):
                if not item.get(required):
                    raise ValueError(f"Benchmark line {line_no} is missing {required!r}")
            rows.append(item)
    if len({row["query_id"] for row in rows}) != len(rows):
        raise ValueError("Benchmark contains duplicate query_id values")
    return rows


def validate_artifacts() -> dict[str, Any]:
    benchmark = load_benchmark()
    if not RESULTS_JSON.exists():
        raise FileNotFoundError(f"Missing retrieval results: {RESULTS_JSON}")
    runs = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
    if not isinstance(runs, list):
        raise ValueError("multilingual_results.json must contain a JSON list")

    expected_ids = {str(row["query_id"]) for row in benchmark}
    result_ids = {str(row.get("query_id")) for row in runs}
    methods = {str(row.get("method")) for row in runs}
    counts = Counter(str(row.get("query_id")) for row in runs)
    mismatches = {
        query_id: counts.get(query_id, 0)
        for query_id in sorted(expected_ids)
        if counts.get(query_id, 0) != len(EXPECTED_METHODS)
    }
    extras = sorted(result_ids - expected_ids)
    missing = sorted(expected_ids - result_ids)

    if missing or extras or mismatches:
        raise ValueError(
            f"Benchmark/results mismatch. Missing={missing}; extras={extras}; "
            f"runs_per_query_not_4={mismatches}"
        )
    if methods != EXPECTED_METHODS:
        raise ValueError(
            f"Unexpected method set. Expected={sorted(EXPECTED_METHODS)}, got={sorted(methods)}"
        )

    ranked_count = sum(len(row.get("results") or []) for row in runs)
    if RESULTS_CSV.exists():
        with RESULTS_CSV.open("r", encoding="utf-8-sig", newline="") as handle:
            csv_count = sum(1 for _ in csv.DictReader(handle))
    else:
        csv_count = None

    if csv_count is not None and csv_count != ranked_count:
        raise ValueError(
            f"JSON/CSV ranked-row mismatch: JSON={ranked_count}, CSV={csv_count}"
        )

    label_statuses = Counter(
        str(row.get("judgement_status", "missing")) for row in benchmark
    )
    relevant_counts = {
        str(row["query_id"]): len(row.get("relevant_chunk_ids") or [])
        for row in benchmark
    }

    return {
        "benchmark_queries": len(benchmark),
        "result_runs": len(runs),
        "methods": sorted(methods),
        "unique_result_queries": len(result_ids),
        "ranked_passages_in_json": ranked_count,
        "ranked_rows_in_csv": csv_count,
        "judgement_status_counts": dict(label_statuses),
        "relevant_chunk_ids_per_query": relevant_counts,
        "labels_are_provisional": any(
            "provisional" in status.casefold() or status == "pending"
            for status in label_statuses
        ),
    }


def database_smoke_check() -> dict[str, Any]:
    """Read-only connection/corpus/filter smoke check against the local research DB."""
    load_env_file()
    # Import only after ROOT and .env are prepared.
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from database.connection import connect
    from retrieval.corpus import load_research_corpus
    from retrieval.filters import filter_passages

    with connect() as conn:
        identity = conn.execute(
            "SELECT current_database(), current_user"
        ).fetchone()
        corpus = load_research_corpus(conn, allow_research_only=True)

    filtered = filter_passages(corpus)
    original_ids = {str(row.get("chunk_id")) for row in corpus}
    filtered_ids = {str(row.get("chunk_id")) for row in filtered}

    checks = {
        # Previously confirmed live Database V1 examples.
        "arabic_title_page_24052_excluded": "24052" in original_ids and "24052" not in filtered_ids,
        "arabic_bibliography_24058_excluded": "24058" in original_ids and "24058" not in filtered_ids,
        "arabic_clinical_passage_24133_kept": "24133" in original_ids and "24133" in filtered_ids,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise AssertionError(f"Live corpus filter smoke checks failed: {failed}")

    return {
        "database": str(identity[0]),
        "database_user": str(identity[1]),
        "original_passages": len(corpus),
        "eligible_passages_after_filters": len(filtered),
        "excluded_passages": len(corpus) - len(filtered),
        "sample_filter_checks": checks,
    }


def read_evaluation_summary() -> list[dict[str, str]]:
    path = ROOT / "experiments" / "retrieval" / "results" / "evaluation_summary.csv"
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def make_report(checks: list[dict[str, Any]], artifact_info: dict[str, Any] | None,
                db_info: dict[str, Any] | None, evaluation_info: list[dict[str, str]],
                interpreter_info: dict[str, Any]) -> str:
    lines = [
        "# MedQuery Task 03 — Final Validation Report",
        "",
        f"- Generated (UTC): {datetime.now(timezone.utc).isoformat()}",
        f"- Branch/worktree root: `{ROOT}`",
        f"- Python executable: `{sys.executable}`",
        f"- Virtual environment: `{interpreter_info['is_venv']}`",
        "",
        "> This report distinguishes software/test validation from retrieval-quality evaluation. "
        "The current relevance labels are provisional; the reported ranking metrics are not a clinically validated gold-standard result.",
        "",
        "## Validation checks",
        "",
        "| Check | Status | Details |",
        "|---|---|---|",
    ]
    lines.append(
        f"| Python environment | {interpreter_info['status']} | `{interpreter_info['prefix']}` |"
    )
    for item in checks:
        details = item.get("details", "") or item.get("log", "")
        details = str(details).replace("|", "\\|").replace("\n", " ")[:240]
        lines.append(f"| {item['name']} | {item['status']} | {details} |")

    if db_info:
        lines += [
            "",
            "## Database and evidence-filter smoke test",
            "",
            f"- Database: `{db_info['database']}` (user `{db_info['database_user']}`)",
            f"- Research passages loaded: **{db_info['original_passages']:,}**",
            f"- Passages after evidence filters: **{db_info['eligible_passages_after_filters']:,}**",
            f"- Excluded by filters: **{db_info['excluded_passages']:,}**",
            "",
            "| Sample check | Result |",
            "|---|---|",
        ]
        for name, passed in db_info["sample_filter_checks"].items():
            lines.append(f"| `{name}` | {'PASS' if passed else 'FAIL'} |")

    if artifact_info:
        lines += [
            "",
            "## Existing multilingual experiment artifacts",
            "",
            f"- Benchmark questions: **{artifact_info['benchmark_queries']}**",
            f"- Retrieval runs: **{artifact_info['result_runs']}**",
            f"- Methods: {', '.join(artifact_info['methods'])}",
            f"- Ranked passage rows: **{artifact_info['ranked_passages_in_json']}**",
            f"- Matching CSV rows: **{artifact_info['ranked_rows_in_csv']}**",
            f"- Judgment statuses: `{artifact_info['judgement_status_counts']}`",
            "",
            "### Current evaluation summary",
            "",
            "| Method | Queries | P@5 | Recall@5 | MRR | Mean latency (s) | Judgment status |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
        for row in evaluation_info:
            lines.append(
                "| {method} | {queries_evaluated} | {precision_at_5} | {recall_at_5} | {mrr} | {mean_latency_seconds} | {judgement_status} |".format(
                    method=row.get("method", ""),
                    queries_evaluated=row.get("queries_evaluated", ""),
                    precision_at_5=row.get("precision_at_5", ""),
                    recall_at_5=row.get("recall_at_5", ""),
                    mrr=row.get("mrr", ""),
                    mean_latency_seconds=row.get("mean_latency_seconds", ""),
                    judgement_status=row.get("judgement_status", ""),
                )
            )

    lines += [
        "",
        "## Test interpretation and handoff notes",
        "",
        "- Retrieval unit tests were previously run separately: **35/35 passed** (recorded in the project conversation).",
        "- The multilingual retrieval benchmark was already executed: **10 queries × 4 methods = 40 runs**. This validation runner verifies those saved artifacts; it does not rerun the embedding or reranking models.",
        "- The database smoke test is read-only and verifies corpus loading plus three previously checked Arabic title/bibliography/content filter examples.",
        "- The full repository test suite is run by this script and its complete output is saved as `full_unittest.log`.",
        "- `compileall.log`, `evaluation.log`, `database_smoke.json`, `benchmark_artifact_check.json`, and `validation_report.json` are saved alongside this report.",
        "- Relevance judgments must be reviewed by a human/domain reviewer before describing P@5, Recall@5, or MRR as final benchmark metrics.",
        "- All corpus data remains research-only/staged; this report does not imply clinical approval or deployment readiness.",
        "",
        "## What this report does not do",
        "",
        "- It does not rerun the expensive multilingual retrieval experiment.",
        "- It does not change the database, benchmark, retrieval configuration, or source documents.",
        "- It does not commit or push Git changes.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    os.chdir(ROOT)

    in_venv = sys.prefix != sys.base_prefix
    interpreter_info = {
        "is_venv": in_venv,
        "prefix": sys.prefix,
        "base_prefix": sys.base_prefix,
        "status": "PASS" if in_venv else "WARNING",
    }

    checks: list[dict[str, Any]] = []

    # 1. Compile source files.
    checks.append(run_command(
        "Python compile check",
        [sys.executable, "-m", "compileall", "-q", "retrieval", "experiments/retrieval"],
        "compileall.log",
    ))

    # 2. Run the complete repository unit-test suite.
    unittest_result = run_command(
        "Full repository unittest suite",
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        "full_unittest.log",
    )
    output = unittest_result.get("output", "")
    match = re.search(r"Ran\s+(\d+)\s+tests?", output)
    unittest_result["details"] = (
        f"tests_run={match.group(1)}; see full_unittest.log"
        if match else "Test count not parsed; see full_unittest.log"
    )
    checks.append(unittest_result)

    # 3. Refresh metrics from already-saved retrieval results (no models rerun).
    if EVALUATOR.exists() and RESULTS_JSON.exists():
        checks.append(run_command(
            "Recalculate metrics from saved benchmark results",
            [sys.executable, str(EVALUATOR)],
            "evaluation.log",
        ))
    else:
        checks.append({
            "name": "Recalculate metrics from saved benchmark results",
            "status": "FAIL",
            "details": "Missing evaluate_results.py or multilingual_results.json",
            "log": None,
        })

    # 4. Benchmark artifact integrity.
    artifact_info = None
    try:
        artifact_info = validate_artifacts()
        write_text(OUTPUT_DIR / "benchmark_artifact_check.json",
                   json.dumps(artifact_info, ensure_ascii=False, indent=2))
        checks.append({
            "name": "Benchmark artifact integrity (10 queries × 4 methods)",
            "status": "PASS",
            "details": f"{artifact_info['result_runs']} runs; {artifact_info['ranked_passages_in_json']} ranked passages; CSV rows={artifact_info['ranked_rows_in_csv']}",
            "log": "benchmark_artifact_check.json",
        })
    except Exception as exc:
        artifact_info = None
        write_text(OUTPUT_DIR / "benchmark_artifact_check.json", traceback.format_exc())
        checks.append({
            "name": "Benchmark artifact integrity (10 queries × 4 methods)",
            "status": "FAIL",
            "details": str(exc),
            "log": "benchmark_artifact_check.json",
        })

    # 5. Database/corpus/filter smoke test (read-only).
    db_info = None
    try:
        db_info = database_smoke_check()
        write_text(OUTPUT_DIR / "database_smoke.json",
                   json.dumps(db_info, ensure_ascii=False, indent=2))
        checks.append({
            "name": "Read-only database/corpus/filter smoke test",
            "status": "PASS",
            "details": f"loaded={db_info['original_passages']}; filtered={db_info['eligible_passages_after_filters']}; excluded={db_info['excluded_passages']}",
            "log": "database_smoke.json",
        })
    except Exception as exc:
        db_info = None
        write_text(OUTPUT_DIR / "database_smoke.json",
                   json.dumps({"error": str(exc), "traceback": traceback.format_exc()}, indent=2))
        checks.append({
            "name": "Read-only database/corpus/filter smoke test",
            "status": "FAIL",
            "details": str(exc),
            "log": "database_smoke.json",
        })

    # 6. Git whitespace/conflict-marker check.
    git_diff = run_command(
        "Git diff whitespace check",
        ["git", "diff", "--check"],
        "git_diff_check.log",
    )
    checks.append(git_diff)

    evaluation_info = read_evaluation_summary()
    report = make_report(checks, artifact_info, db_info, evaluation_info, interpreter_info)
    write_text(OUTPUT_DIR / "validation_report.md", report)

    report_json = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "root": str(ROOT),
        "python_executable": sys.executable,
        "interpreter": interpreter_info,
        "checks": [
            {key: value for key, value in item.items() if key != "output"}
            for item in checks
        ],
        "benchmark_artifacts": artifact_info,
        "database_smoke": db_info,
        "evaluation_summary": evaluation_info,
        "all_technical_checks_passed": all(item["status"] == "PASS" for item in checks)
            and in_venv,
        "relevance_labels_are_provisional": bool(
            artifact_info and artifact_info.get("labels_are_provisional")
        ),
    }
    write_text(OUTPUT_DIR / "validation_report.json",
               json.dumps(report_json, ensure_ascii=False, indent=2, default=str))

    print("\n" + "=" * 72)
    print("MEDQUERY TASK 03 — FINAL VALIDATION")
    print("=" * 72)
    print(f"Python: {sys.executable}")
    if in_venv:
        print("Virtual environment: YES")
    else:
        print("Virtual environment: NO — use .venv\\Scripts\\python.exe")
    for item in checks:
        print(f"[{item['status']}] {item['name']}: {item.get('details', item.get('log', ''))}")
    print("\nSaved handoff report:")
    print(OUTPUT_DIR / "validation_report.md")
    print("Saved machine-readable report:")
    print(OUTPUT_DIR / "validation_report.json")
    print("Raw logs:", OUTPUT_DIR)

    if not in_venv or any(item["status"] != "PASS" for item in checks):
        print("\nVALIDATION STATUS: ATTENTION REQUIRED — see validation_report.md")
        return 1

    print("\nVALIDATION STATUS: TECHNICAL CHECKS PASSED")
    if report_json["relevance_labels_are_provisional"]:
        print("NOTE: Retrieval-quality metrics remain provisional until relevance judgments are fully reviewed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
