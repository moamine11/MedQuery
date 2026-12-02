"""Check the Phase 0 SQL reports and fingerprint export against the V1 baseline."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re

from ingestion.embeddings import DEFAULT_MODEL, get_model_spec


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(evidence, v1_results):
    reports = []
    for name in ("medical_rag_v2", "medical_rag_v2_rehearsal"):
        report = json.loads((evidence / f"{name}.json").read_text())
        require(report.pop("database") == name, f"Wrong database in {name}.json")
        reports.append(report)
    baseline, rehearsal = reports
    require(baseline == rehearsal, "Baseline and rehearsal validation reports differ")

    expected = {
        "counts": dict(
            documents=96, pdf_assets=98, extracted_pages=6884, chunks=14610,
            chunk_spans=104385, chunk_embeddings=14610, clinical_reviews=0,
            retrievable_chunks=0, retrievable_embeddings=0, retrievable_citations=0,
        ),
        "migrations": [[1, "core"], [2, "publication"]],
        "extensions": {"vector": ["0.8.7", "public"], "plpgsql": ["1.0", "pg_catalog"]},
        "schema_objects": {"S": 14, "i": 69, "r": 23, "v": 5},
        "constraints": {"c": 51, "f": 41, "p": 23, "u": 24},
        "trigger_count": 13,
        "allowed_extractions": 0,
        "unvalidated_constraints": 0,
        "unusable_indexes": 0,
        "chunks_without_citations": 0,
        "chunks_without_exactly_one_embedding": 0,
    }
    unknown = {"use_status": "unknown", "external_embedding_status": "unknown"}
    expected["version_permissions"] = [dict(unknown, status="staged", count=96)]
    expected["asset_permissions"] = [dict(unknown, count=98)]
    expected["extraction_status"] = [
        dict(status="completed", is_selected=False, count=85),
        dict(status="staged", is_selected=False, count=11),
    ]
    view_options = ["security_barrier=true"]
    expected["views"] = {
        "retrievable_chunks": view_options, "retrievable_embeddings": view_options,
        "retrievable_citations": view_options, "extraction_permissions": [], "latest_clinical_reviews": [],
    }
    for key, value in expected.items():
        require(baseline[key] == value, f"Unexpected V1 baseline result for {key}")

    model = json.loads((v1_results / "embed/embedding_model.json").read_text())
    spec = get_model_spec(DEFAULT_MODEL)
    require(all(spec[key] == model[key] for key in spec), "V1 embedding settings differ from pinned model")
    record, = baseline["models"]
    model_id = record.pop("id")
    require(all(model[key] == value for key, value in record.items()), "Database embedding settings differ")
    vectors = baseline["vector_layout"]
    require(vectors["min_dims"] == vectors["max_dims"] == 384, "Incorrect stored dimensions")
    require(vectors["metrics"] == ["cosine"] and vectors["model_ids"] == [model_id], "Incorrect vector model")
    require(0.999999 <= vectors["min_norm"] <= vectors["max_norm"] <= 1.000001, "Unexpected vector norms")
    print("PASS documented counts, staging, retrieval, catalog checks and embedding configuration")

    manifest = json.loads((v1_results / "manifests/extraction_selection_manifest.json").read_text())
    assets = Counter(
        (f"medquery://{item['collection']}/{item['asset_path']}", item["sha256"], item["bytes"], item["asset_role"])
        for item in manifest["eligible_assets"]
    )
    require(assets == Counter(map(tuple, baseline["assets"])), "Restored assets differ from V1 selection")
    selected_digests = {row[1] for row in assets}
    duplicate_exclusions = [
        item for item in manifest["excluded_assets"] if item["sha256"] in selected_digests
    ]
    require(
        len(duplicate_exclusions) == 7
        and all(item["exclusion_reasons"] == ["exact_sha256_duplicate_extracted_via_therapeutic_guidelines"]
                for item in duplicate_exclusions),
        "Unexpected V1 excluded asset with a selected SHA-256",
    )
    selected_uris = {row[0] for row in assets}
    require(
        all(f"medquery://{item['collection']}/{item['asset_path']}" not in selected_uris
            for item in manifest["excluded_assets"]),
        "An excluded asset URI appears in the restored database",
    )
    print("PASS all 98 asset URI/digest/size/role tuples match, and all 203 excluded URIs are absent")
    print("Seven excluded paths share SHA-256 digests with their manifest-selected copies")

    keys = set()
    counts = Counter()
    with (evidence / "baseline-rows.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            key = row["relation"], row["primary_key"]
            require(key not in keys and isinstance(json.loads(key[1]), list), f"Invalid row key {key}")
            require(re.fullmatch(r"[0-9a-f]{64}", row["sha256"]), f"Invalid SHA-256 for {key}")
            keys.add(key)
            counts[row["relation"]] += 1
    require(len(keys) == 155133, "Unexpected fingerprint count")
    print("PASS 155,133 unique row fingerprints")
    for table, count in sorted(counts.items()):
        print(f"{table},{count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("v1_results", type=Path)
    args = parser.parse_args()
    verify(args.evidence, args.v1_results)
