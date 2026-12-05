"""Prepare checksummed ENSIA batches from an existing reviewed selection.

Never promote an inventory-only candidate, approve a transfer, or load a database.
"""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pymupdf
from ingestion import hpc_v2, ensia_batch
from ingestion.academic_policy import manifest_processing_decision
from ingestion.ensia_archive import INPUT_CHECKSUMS, write_archive
from ingestion.intake import asset_parts


def read_queue(path):
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as archive:
            content = archive.read("candidate_queue.csv").decode("utf-8-sig")
    else:
        content = path.read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(content.splitlines()))
    by_sha = {row["sha256"]: row for row in rows}
    if not rows or len(by_sha) != len(rows):
        raise ValueError("Candidate queue must contain unique PDF SHA-256 identities")
    return by_sha


def read_selected(path):
    value = hpc_v2.read_json(path)
    if value.get("schema_version") != 1 or not isinstance(value.get("eligible_assets"), list):
        raise ValueError(f"Not a selection manifest: {path}")
    return value


def source_file(root, row):
    root = root.resolve(strict=True)
    path = root.joinpath(*asset_parts(row["path"])).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Source is missing or outside the raw root")
    return path


def partition(bundles, max_pages):
    if max_pages < 1:
        raise ValueError("Page budget must be positive")
    batch, count = [], 0
    for bundle in bundles:
        size = sum(a["pages"] for a in bundle)
        if batch and count + size > max_pages:
            yield batch
            batch, count = [], 0
        batch.extend(bundle)
        count += size
    if batch:
        yield batch


def plan(args):
    queue = read_queue(args.queue)
    selection = read_selected(args.reviewed)
    baseline = {a["sha256"] for a in read_selected(args.baseline)["eligible_assets"]}
    completed = {a["sha256"] for path in args.completed for a in read_selected(path)["eligible_assets"]}
    if selection.get("v2_scope") != "future_private_academic_V2_delta":
        raise ValueError("Only a reviewed full V2 delta is supported for this first processing stage")
    assets = selection["eligible_assets"]
    by_sha = {a["sha256"]: a for a in assets}
    if len(by_sha) != len(assets):
        raise ValueError("Reviewed selection has duplicate hashes")
    groups = defaultdict(list)
    for item in assets:
        groups[(item["collection"], item["record_id"])].append(item)

    statuses = {}
    accepted = []
    for bundle in groups.values():
        reasons = []
        keys = {a["asset_key"] for a in bundle}
        for a in bundle:
            sha = a["sha256"]
            if sha in baseline:
                reasons.append("baseline_overlap")
            if sha in completed:
                reasons.append("reported_completed")
            row = queue.get(sha)
            if not row:
                reasons.append("not_in_candidate_queue")
            elif int(row["pages"]) != a["pages"] or int(row["bytes"]) != a["bytes"]:
                reasons.append("inventory_observation_mismatch")
            if a["collection"] not in hpc_v2.COLLECTIONS or not manifest_processing_decision(
                    a, batch_authorization=selection.get("academic_authorization")).eligible:
                reasons.append("policy_or_collection_review")
            if a["primary_asset_key"] not in keys or not set(a["annex_asset_keys"]).issubset(keys):
                reasons.append("incomplete_bundle")
        for a in bundle:
            statuses[a["sha256"]] = "|".join(sorted(set(reasons))) if reasons else "reviewed_candidate"
        if not reasons:
            accepted.append(bundle)

    # Prefer a small complete bundle first, without breaking the bundle or removing any pages.
    accepted.sort(key=lambda b: (sum(a["pages"] for a in b), b[0]["record_id"]))
    batches = []
    if accepted and sum(a["pages"] for a in accepted[0]) <= args.pilot_pages:
        pilot = accepted.pop(0)
        batches.append(pilot)
    batches.extend(partition(accepted, args.max_pages))
    args.output.mkdir(parents=True, exist_ok=False)
    summary = []
    for index, batch in enumerate(batches, 1):
        label = f"batch_{index:03d}"
        directory = args.output / label
        directory.mkdir()
        portable = {k: selection[k] for k in ("schema_version", "v2_phase", "v2_scope")}
        if selection.get("academic_authorization") is not None:
            portable["academic_authorization"] = selection["academic_authorization"]
        portable.update(inventories={}, excluded_assets=[], collection_roots={
            a["collection"]: f"raw/{a['collection']}" for a in batch
        }, eligible_assets=[{**a, "collection_root": f"raw/{a['collection']}"} for a in batch],
            v2_load_authorized=False, v2_hpc_transfer_authorized=False, v2_execution_authorized=False)
        # Do not expose local inventory paths on HPC. Keep the source manifest and inventory references locally.
        for a in portable["eligible_assets"]:
            a.pop("inventory_path", None)
        hpc_v2.write_json(directory / "selection.json", portable)
        hpc_v2.write_json(directory / "local_sources.json", {
            "reviewed_manifest": str(args.reviewed.resolve()),
            "reviewed_manifest_sha256": hpc_v2.file_hash(args.reviewed),
            "inventory_paths": selection.get("inventories", {}),
            "sources": {a["asset_key"]: queue[a["sha256"]]["path"] for a in batch}
        })
        pages = sum(a["pages"] for a in batch)
        approval = {
            "purpose": "corpus", "transfer_authorized": False, "processing_authorized": False,
            "source_selection_sha256": hpc_v2.file_hash(directory / "selection.json"),
            "ensia_controls_reference": "", "quality_release_reference": "", "artifact_return_reference": "",
            "estimated_required_free_bytes": ensia_batch.storage_reserve(pages),
            "transfer_ready_assets": [
                {"asset_key": a["asset_key"], "sha256": a["sha256"], "source_scope_reference": ""}
                for a in batch
            ],
        }
        hpc_v2.write_json(directory / "approval.json", approval)
        summary.append({"batch": label, "pdfs": len(batch), "pages": pages,
                        "bytes": sum(a["bytes"] for a in batch)})
    with (args.output / "coverage.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["sha256", "path", "pages", "status"])
        writer.writeheader()
        for sha, row in queue.items():
            status = ("baseline_overlap" if sha in baseline else "reported_completed" if sha in completed
                      else statuses.get(sha, "needs_reviewed_metadata"))
            writer.writerow({"sha256": sha, "path": row["path"], "pages": row["pages"], "status": status})
    result = {"queue": len(queue), "reviewed_selection": len(assets), "batches": summary,
              "planned_pdfs": sum(b["pdfs"] for b in summary),
              "planned_pages": sum(b["pages"] for b in summary),
              "candidate_status_counts": dict(Counter(
                  "baseline_overlap" if sha in baseline else "reported_completed" if sha in completed
                  else statuses.get(sha, "needs_reviewed_metadata") for sha in queue))}
    hpc_v2.write_json(args.output / "summary.json", result)
    print(json.dumps(result, indent=2))


def build(args):
    directory = args.batch.resolve(strict=True)
    selection_path = directory / "selection.json"
    approval_path = directory / "approval.json"
    assets, _, _ = ensia_batch.decision(selection_path, approval_path)
    local = hpc_v2.read_json(directory / "local_sources.json")
    reviewed = Path(local["reviewed_manifest"])
    if hpc_v2.file_hash(reviewed) != local["reviewed_manifest_sha256"]:
        raise ValueError("Original reviewed selection has changed")
    original = {a["asset_key"]: a for a in read_selected(reviewed)["eligible_assets"]}
    files = {"manifests/reviewed_selection.json": selection_path,
             "manifests/ensia_transfer_decision.json": approval_path}
    path_map = {}
    for key, item in assets.items():
        # Require equality to the reviewed item, except for portable root and private path.
        prior = original[key]
        stripped = lambda a: {k: v for k, v in a.items() if k not in {"collection_root", "inventory_path"}}
        if stripped(item) != stripped(prior):
            raise ValueError(f"Selection changed from reviewed metadata: {key}")
        source = source_file(args.raw_root, {"path": local["sources"][key]})
        if source.stat().st_size != item["bytes"] or hpc_v2.file_hash(source) != item["sha256"]:
            raise ValueError(f"Source bytes changed: {key}")
        with pymupdf.open(source) as pdf:
            if not pdf.is_pdf or pdf.needs_pass or pdf.page_count != item["pages"]:
                raise ValueError(f"PDF page count or readability changed: {key}")
        member = ensia_batch.portable_path(item)
        if member in files:
            raise ValueError(f"Duplicate archive path: {member}")
        files[member] = source
        path_map[key] = member
    if args.output.exists() or args.output.with_suffix(".zip.sha256").exists():
        raise FileExistsError(args.output)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "path_map.json"
        hpc_v2.write_json(path, path_map)
        write_archive(args.output, {**files, "manifests/path_map.json": path}, INPUT_CHECKSUMS)
    print(args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    p = commands.add_parser("plan")
    for field in ("queue", "reviewed", "baseline", "output"):
        p.add_argument(f"--{field}", type=Path, required=True)
    p.add_argument("--completed", type=Path, action="append", default=[],
                   help="Only use manifests whose complete compatible outputs you have verified")
    p.add_argument("--max-pages", type=int, default=1500)
    p.add_argument("--pilot-pages", type=int, default=100)
    p.set_defaults(func=plan)
    b = commands.add_parser("build")
    for field in ("batch", "raw-root", "output"):
        b.add_argument(f"--{field}", type=Path, required=True)
    b.set_defaults(func=build)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
