
"""MedQuery Task 03: Multilingual retrieval experiments.

Compares:
1. BM25 keyword retrieval
2. E5-small dense retrieval
3. Hybrid BM25 + E5-small with RRF
4. Hybrid retrieval with BGE cross-encoder reranking

All methods use the same evidence-filtered research corpus.
"""

import os
import sys
import json
import csv
from pathlib import Path
from time import perf_counter


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)

# Add project root BEFORE importing project modules.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BENCHMARK_PATH = ROOT / "experiments" / "retrieval" / "benchmark.jsonl"
RESULTS_DIR = ROOT / "experiments" / "retrieval" / "results"

TOP_K = 5
CANDIDATE_K = 50
RERANKER_DEVICE = "cpu"

RESULTS_DIR.mkdir(parents=True, exist_ok=True)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# ============================================================
# 2. LOAD ENVIRONMENT
# ============================================================

def load_environment():

    env_file = ROOT / ".env"

    if not env_file.exists():
        raise FileNotFoundError(
            f"Environment file not found: {env_file}"
        )

    for line in env_file.read_text(encoding="utf-8").splitlines():

        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)

        key = key.strip()
        value = value.strip().strip('"').strip("'")

        os.environ[key] = value

        if key == "POSTGRES_PASSWORD":
            os.environ["PGPASSWORD"] = value

    # Models are already cached locally.
    os.environ["HF_HUB_OFFLINE"] = "1"


load_environment()


# ============================================================
# 3. IMPORT PROJECT COMPONENTS
# ============================================================

from database.connection import connect

from retrieval.corpus import load_research_corpus
from retrieval.filters import RetrievalFilters, filter_passages
from retrieval.pipeline import RetrievalPipeline
from retrieval.reranker import CrossEncoderReranker


# ============================================================
# 4. LOAD BENCHMARK QUESTIONS
# ============================================================

def load_benchmark():

    if not BENCHMARK_PATH.exists():
        raise FileNotFoundError(
            f"Benchmark file not found: {BENCHMARK_PATH}"
        )

    queries = []

    with BENCHMARK_PATH.open("r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            try:
                record = json.loads(line)

            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON on line {line_number}"
                ) from exc

            required = ("query_id", "language", "query")

            if not all(record.get(key) for key in required):
                raise ValueError(
                    f"Missing required benchmark fields on line {line_number}"
                )

            queries.append(record)

    if not queries:
        raise ValueError("Benchmark contains no queries.")

    return queries


# ============================================================
# 5. PREPARE PASSAGE OUTPUT
# ============================================================

def simplify_passage(item, fallback_rank):

    citations = item.get("spans") or item.get("citations") or []

    chunk_id = item.get("chunk_id")

    if chunk_id is None:
        chunk_id = item.get("id", "")

    return {
        "rank": item.get("rank") or fallback_rank,
        "chunk_id": str(chunk_id),
        "score": item.get("score"),
        "bm25_score": item.get("bm25_score"),
        "reranker_score": item.get("reranker_score"),

        "title": item.get("title_as_published"),
        "issuer": item.get("issuer_name"),

        "document_language": item.get("language_tag"),

        "jurisdiction": (
            item.get("jurisdiction")
            or item.get("jurisdiction_codes")
            or []
        ),

        "jurisdiction_relation": item.get("jurisdiction_relation"),

        "specialty": (
            item.get("specialty")
            or item.get("specialties")
            or []
        ),

        "document_type": item.get("document_type"),
        "section": item.get("heading"),

        "citations": citations,
        "text": item.get("retrieval_text", ""),
    }


def get_display_score(passage):

    if passage["reranker_score"] is not None:
        return passage["reranker_score"]

    if passage["bm25_score"] is not None:
        return passage["bm25_score"]

    return passage["score"]


def get_page(passage):

    citations = passage.get("citations") or []

    if not citations:
        return "Unknown"

    citation = citations[0]

    return (
        citation.get("printed_page_label")
        or citation.get("page_index")
        or "Unknown"
    )


# ============================================================
# 6. SAVE RESULTS
# ============================================================

def save_results(experiments):

    json_path = RESULTS_DIR / "multilingual_results.json"
    csv_path = RESULTS_DIR / "multilingual_results.csv"

    # --------------------------------------------------------
    # Detailed JSON output
    # --------------------------------------------------------

    with json_path.open("w", encoding="utf-8") as file:

        json.dump(
            experiments,
            file,
            ensure_ascii=False,
            indent=2,
            default=str,
        )

    # --------------------------------------------------------
    # Flat CSV output for Excel and reporting
    # --------------------------------------------------------

    columns = [
        "query_id",
        "query_language",
        "query",
        "method",
        "latency_seconds",
        "index_build_seconds",
        "reranker_latency_seconds",
        "original_corpus_count",
        "eligible_corpus_count",
        "candidate_count",
        "rank",
        "chunk_id",
        "score",
        "bm25_score",
        "reranker_score",
        "title",
        "issuer",
        "document_language",
        "jurisdiction",
        "jurisdiction_relation",
        "specialty",
        "document_type",
        "section",
        "page",
        "citations",
        "text",
    ]

    with csv_path.open(
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as file:

        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for experiment in experiments:

            for passage in experiment["results"]:

                writer.writerow({

                    "query_id": experiment["query_id"],
                    "query_language": experiment["query_language"],
                    "query": experiment["query"],

                    "method": experiment["method"],

                    "latency_seconds": experiment["latency_seconds"],

                    "index_build_seconds": experiment["index_build_seconds"],

                    "reranker_latency_seconds": experiment[
                        "reranker_latency_seconds"
                    ],

                    "original_corpus_count": experiment[
                        "original_corpus_count"
                    ],

                    "eligible_corpus_count": experiment[
                        "eligible_corpus_count"
                    ],

                    "candidate_count": experiment["candidate_count"],

                    "rank": passage["rank"],
                    "chunk_id": passage["chunk_id"],

                    "score": passage["score"],
                    "bm25_score": passage["bm25_score"],
                    "reranker_score": passage["reranker_score"],

                    "title": passage["title"],
                    "issuer": passage["issuer"],

                    "document_language": passage["document_language"],

                    "jurisdiction": json.dumps(
                        passage["jurisdiction"],
                        ensure_ascii=False,
                    ),

                    "jurisdiction_relation": passage[
                        "jurisdiction_relation"
                    ],

                    "specialty": json.dumps(
                        passage["specialty"],
                        ensure_ascii=False,
                    ),

                    "document_type": passage["document_type"],
                    "section": passage["section"],
                    "page": get_page(passage),

                    "citations": json.dumps(
                        passage["citations"],
                        ensure_ascii=False,
                        default=str,
                    ),

                    "text": passage["text"],
                })

    print("\nResults saved:")
    print(f"JSON: {json_path}")
    print(f"CSV:  {csv_path}")


# ============================================================
# 7. MAIN EXPERIMENT
# ============================================================

def main():

    queries = load_benchmark()

    experiments = []

    print("=" * 75)
    print("MEDQUERY - TASK 03")
    print("MULTILINGUAL INFORMATION RETRIEVAL EXPERIMENTS")
    print("=" * 75)

    with connect() as conn:

        print("\nConnected to Database V1.")

        # ----------------------------------------------------
        # A. Load original corpus
        # ----------------------------------------------------

        print("\nLoading research corpus...")

        passages = load_research_corpus(
            conn,
            allow_research_only=True,
        )

        original_count = len(passages)

        print(f"Original passages: {original_count:,}")

        # ----------------------------------------------------
        # B. Apply evidence filters ONCE
        # ----------------------------------------------------

        print("\nApplying evidence-quality filters...")

        retrieval_filters = RetrievalFilters()

        eligible_passages = filter_passages(
            passages,
            retrieval_filters,
        )

        eligible_count = len(eligible_passages)

        removed_count = original_count - eligible_count

        print(f"Eligible passages: {eligible_count:,}")
        print(f"Removed passages:  {removed_count:,}")

        if not eligible_passages:
            raise RuntimeError(
                "Evidence filtering removed the entire corpus."
            )

        # ----------------------------------------------------
        # C. Load models
        # ----------------------------------------------------

        print("\nLoading cached E5-small and reranker models...")

        reranker = CrossEncoderReranker(
            device=RERANKER_DEVICE,
            local_files_only=True,
        )

        # ----------------------------------------------------
        # D. Initialize ONE pipeline using the filtered corpus
        # ----------------------------------------------------

        print("\nInitializing retrieval pipeline...")

        index_start = perf_counter()

        pipeline = RetrievalPipeline(
            conn,
            corpus=eligible_passages,
            reranker=reranker,
            allow_research_only=True,
        )

        index_build_seconds = perf_counter() - index_start

        print("Pipeline ready.")
        print(f"BM25 index built in: {index_build_seconds:.3f}s")
        print(f"BM25 documents: {pipeline.bm25.document_count:,}")

        # ----------------------------------------------------
        # E. Define all four retrieval configurations
        # ----------------------------------------------------

        experiment_modes = [
            ("BM25", "bm25", False),
            ("DENSE", "dense", False),
            ("HYBRID", "hybrid", False),
            ("HYBRID_RERANKED", "hybrid", True),
        ]

        # ----------------------------------------------------
        # F. Process benchmark queries
        # ----------------------------------------------------

        for query_number, query_record in enumerate(queries, start=1):

            query_id = query_record["query_id"]
            language = query_record["language"]
            query = query_record["query"]

            print("\n" + "=" * 75)
            print(f"QUERY {query_number}/{len(queries)}: {query_id}")
            print(f"LANGUAGE: {language}")
            print(f"TEXT: {query}")
            print("=" * 75)

            for label, mode, use_reranker in experiment_modes:

                print(f"\nRunning {label}...")

                start = perf_counter()

                result = pipeline.search(
                    query,
                    mode=mode,
                    top_k=TOP_K,
                    candidate_k=CANDIDATE_K,
                    filters=retrieval_filters,
                    rerank=use_reranker,
                    allow_research_only=True,
                )

                elapsed = perf_counter() - start

                # ------------------------------------------------
                # Convert ranked passages into portable records
                # ------------------------------------------------

                ranked_results = [
                    simplify_passage(item, rank)
                    for rank, item in enumerate(
                        result.get("results", []),
                        start=1,
                    )
                ]

                experiment = {

                    "query_id": query_id,
                    "query_language": language,
                    "query": query,

                    "method": label,

                    "latency_seconds": round(elapsed, 4),

                    "index_build_seconds": round(
                        index_build_seconds, 4
                    ),

                    "reranker_latency_seconds": result.get(
                        "reranker_latency_seconds"
                    ),

                    "original_corpus_count": original_count,
                    "eligible_corpus_count": eligible_count,

                    "candidate_count": result.get("candidate_count"),

                    "candidates_before_filter": result.get(
                        "candidates_before_filter"
                    ),

                    "filtered_out_count": result.get(
                        "filtered_out_count"
                    ),

                    "evidence_status": result.get(
                        "evidence_status"
                    ),

                    "configuration": result.get(
                        "configuration", {}
                    ),

                    "judgement_status": query_record.get(
                        "judgement_status", "pending"
                    ),

                    "relevant_chunk_ids": query_record.get(
                        "relevant_chunk_ids", []
                    ),

                    "results": ranked_results,
                }

                experiments.append(experiment)

                # ------------------------------------------------
                # Display results
                # ------------------------------------------------

                print("\n" + "-" * 65)
                print(f"METHOD: {label}")
                print(f"Latency: {elapsed:.3f}s")

                print(
                    "Candidates:",
                    result.get("candidate_count"),
                )

                if use_reranker:
                    print(
                        "Reranker latency:",
                        f'{result.get("reranker_latency_seconds", 0):.3f}s',
                    )

                print(
                    "Evidence status:",
                    result.get("evidence_status"),
                )

                for passage in ranked_results[:3]:

                    score = get_display_score(passage)
                    page = get_page(passage)

                    print(
                        f"\n  Rank {passage['rank']}: "
                        f"{passage['title']}"
                    )

                    print(f"  Score: {score}")
                    print(
                        f"  Document language: "
                        f"{passage['document_language']}"
                    )
                    print(f"  Section: {passage['section']}")
                    print(f"  Page: {page}")
                    print(f"  Text: {passage['text'][:250]}")

            # Save a checkpoint after finishing each query.
            # This prevents losing completed runs if a later query fails.

            save_results(experiments)

            print(
                f"\nCheckpoint saved after query "
                f"{query_number}/{len(queries)}."
            )

    # ========================================================
    # 8. FINAL SUMMARY
    # ========================================================

    print("\n" + "=" * 75)
    print("ALL MULTILINGUAL EXPERIMENTS COMPLETED")
    print("=" * 75)

    print(f"Queries: {len(queries)}")
    print(f"Methods: {len(experiment_modes)}")
    print(f"Total experiment runs: {len(experiments)}")

    print(f"Original corpus: {original_count:,}")
    print(f"Eligible corpus: {eligible_count:,}")

    print("\nFinal result files:")
    print(RESULTS_DIR / "multilingual_results.json")
    print(RESULTS_DIR / "multilingual_results.csv")


if __name__ == "__main__":
    main()
