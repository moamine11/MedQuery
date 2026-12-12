"""Read-only inventory of the frozen MedQuery handover. Never grants load or release."""

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile

from ingestion.academic_policy import manifest_processing_decision


def require(condition, label):
    if not condition:
        raise ValueError(label)


def audit(z):
    def read(name):
        return json.loads(z.read(name))

    def rows(name):
        with z.open(name) as stream:
            for line in stream:
                yield json.loads(line)

    files = read("FILE_MANIFEST.json")["files"]
    names = z.namelist()
    require(
        len(names) == len(set(names))
        and set(names) == set(files) | {"FILE_MANIFEST.json"},
        "archive membership",
    )
    for name, entry in files.items():
        with z.open(name) as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        require(
            digest == entry["sha256"] and z.getinfo(name).file_size == entry["bytes"],
            name,
        )

    export = read("EXPORT_MANIFEST.json")
    retention = read("phases/v10/state/retention_register.json")
    require(retention["delete_after_project_presentation"] is True, "retention")
    retained = {b["run_dir"]: set(b["asset_sha256"]) for b in retention["batches"]}
    result = {"files_checked": len(files), "phases": {}}
    temporary = set()
    seen, texts, bound, models = set(), set(), set(), set()
    require([p["version"] for p in export["phases"]] == [5, 7, 9, 10], "phase order")
    for phase in export["phases"]:
        version = phase["version"]
        state = f"phases/v{version}/state"
        summary = read(state + "/summary.json")
        runs = {b["run_dir"]: b for b in summary["batches"]}
        stats = Counter()
        languages, statuses, records = Counter(), Counter(), set()
        for batch in phase["batches"]:
            run = batch["original_run_dir"]
            root = batch["archive_run_dir"] + "/"
            original = runs.pop(run)
            require(original["status"] == "verified_staging", root)
            receipt = read(f"{state}/{batch['batch']}_receipt.json")["sha256"]
            approval_path = f"{state}/{batch['batch']}_approval.json"
            approval = read(approval_path)
            approval_hash = files[approval_path]["sha256"]
            require(
                approval["processing_authorized"] is True
                and Path(run).name == approval_hash + "-visual-corpus"
                and approval_hash == receipt["corpus_approval.json"]
                and approval["source_selection_sha256"]
                == receipt["reviewed_selection.json"],
                root,
            )
            bound.add(approval_path)
            for path, digest in receipt.items():
                require(files[root + path]["sha256"] == digest, root + path)
                bound.add(root + path)
            report = read(root + "verification_report.json")
            require(
                report["storage_compatible"]
                and report["verified_citation_spans"]
                and not report["review_barrier_violations"]
                and report["retrieval_release_authorized"] is False
                and report["clinical_release_authorized"] is False,
                root,
            )
            selection = read(root + "reviewed_selection.json")
            assets = selection["eligible_assets"]
            ids = {a["sha256"] for a in assets}
            require(
                len(ids) == len(assets)
                and ids == set(batch["source_sha256"])
                and not ids.intersection(seen),
                root,
            )
            require(
                {(a["asset_key"], a["sha256"]) for a in assets}
                == {
                    (a["asset_key"], a["sha256"])
                    for a in approval["transfer_ready_assets"]
                },
                root,
            )
            seen.update(ids)
            if version == 10:
                require(retained.pop(run) == ids, "retention coverage")
                temporary.update(ids)
            for a in assets:
                records.add((a["collection"], a["record_id"]))
                decision = manifest_processing_decision(
                    a, batch_authorization=selection.get("academic_authorization")
                )
                stats["manifest_ineligible"] += int(not decision.eligible)
            stats["load_flag_true_batches"] += int(
                selection.get("v2_load_authorized") is True
            )
            stats["inventory_refs"] += len(selection["inventories"])
            stats["batches"] += 1
            pages = {}
            for p in rows(root + "extract/pages.jsonl"):
                key = (p["asset_sha256"], p["physical_page"])
                require(key not in pages, root)
                pages[key] = p["status"]
                statuses[p["status"]] += 1
            require(
                Counter(h for h, _ in pages)
                == {a["sha256"]: a["pages"] for a in assets},
                root,
            )
            chunks = {}
            for c in rows(root + "chunk/chunks.jsonl"):
                cid = c["chunk_id"]
                require(cid not in chunks and c["physical_pages"], root)
                chunks[cid] = c["asset_sha256"]
                languages[c["language_tag"]] += 1
                texts.add(hashlib.sha256(c["retrieval_text"].encode()).digest())
                stats["touch_review"] += int(
                    any(
                        pages[chunks[cid], i] == "needs_review"
                        for i in c["physical_pages"]
                    )
                )
                stats["chunk_flag_true"] += int(c["retrieval_eligible"] is True)
            cited = set()
            for span in rows(root + "chunk/chunk_spans.jsonl"):
                cited.add(span["chunk_id"])
                stats["spans"] += 1
            require(cited == chunks.keys(), root)
            embedded = set()
            for e in rows(root + "embed/chunk_embeddings.jsonl"):
                cid = e["chunk_id"]
                require(
                    cid not in embedded
                    and chunks[cid] == e["asset_sha256"]
                    and len(e["embedding"]) == 384
                    and abs(math.hypot(*e["embedding"]) - 1) < 0.001,
                    root,
                )
                embedded.add(cid)
                models.add(
                    (
                        e["model_name"],
                        e["model_revision"],
                        e["model_config_fingerprint"],
                        e["input_profile"],
                        e["distance_metric"],
                    )
                )
            require(embedded == chunks.keys(), root)
            for key, value in zip(
                ("assets", "pages", "chunks", "embeddings"),
                (len(ids), len(pages), len(chunks), len(embedded)),
            ):
                require(value == batch[key] == original[key], root + key)
                stats[key] += value
            stats["review_items"] += sum(
                1 for _ in rows(root + "extract/review_queue.jsonl")
            )
        require(not runs, "unmatched summary")
        result["phases"][version] = dict(
            stats, languages=languages, statuses=statuses, record_keys=len(records)
        )
    require(
        not retained
        and bound == {n for n in files if files[n]["original_receipt_bound"]},
        "receipt or retention coverage",
    )
    remaining = read("project_metadata/medquery_remaining_reconciliation_v10.json")[
        "records"
    ]
    pending = {r["sha256"] for r in remaining} - temporary
    listed = {
        r["sha256"] for r in read("phases/v10/runner/pending_other_publishers.json")
    }
    scope = read("phases/v9/runner/scope_v6.json")["records"]
    baseline = {r["sha256"] for r in scope if r["execution_status"] == "reuse_existing"}
    excluded = {
        r["sha256"] for r in scope if r["execution_status"] == "excluded_by_owner_scope"
    }
    language = {
        r["sha256"]
        for r in read("phases/v9/runner/remaining_register_v9.json")
        if r["disposition"] == "language_excluded"
    }
    groups = dict(
        baseline=baseline,
        hpc=seen,
        owner_excluded=excluded,
        language_excluded=language,
        pending=pending,
    )
    universe = {r["sha256"] for r in scope}
    require(
        set.union(*groups.values()) == universe
        and sum(map(len, groups.values())) == len(universe) == len(scope),
        "scope partition",
    )
    require(listed <= pending, "pending list")
    result["scope"] = {k: len(v) for k, v in groups.items()}
    result["baseline_digest"] = hashlib.sha256(
        "".join(sorted(baseline)).encode()
    ).hexdigest()
    return dict(
        result,
        receipt_files=len(bound),
        models=sorted(models),
        distinct_texts=len(texts),
        pending=len(pending),
        pending_list=len(listed),
        unlisted=len(pending - listed),
        pending_processed=len(pending & seen),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    path = parser.parse_args().zip
    with path.open("rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest()
            == "83e87a20919a9557c50330e4b234625def395b84d6b43fe2c6d22ec8404e4428",
            "different archive from December 2026 audit",
        )
    with ZipFile(path) as archive:
        print(json.dumps(audit(archive), indent=2, sort_keys=True))
