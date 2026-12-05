"""Prepare only cleared V2 batches and package their verified return artifacts."""

import argparse
import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from ingestion import hpc_v2
from ingestion.ensia_archive import (
    EMBED_FILES, INPUT_CHECKSUMS, RESULT_CHECKSUMS, RESULT_FILES, unpack_verified, verify_outer_checksum, write_archive,
)
from ingestion.intake import asset_parts


def portable_path(asset):
    parts = asset_parts(asset["asset_path"])
    if Path(parts[-1]).suffix.lower() != ".pdf":
        raise ValueError("Full ENSIA input is restricted to PDFs")
    return Path("raw", asset["collection"], *parts).as_posix()


def select(reviewed, allowlist, output):
    current = hpc_v2.read_json(reviewed)
    wanted = hpc_v2.read_json(allowlist)
    if not isinstance(wanted, list) or not wanted or len(set(wanted)) != len(wanted):
        raise ValueError("Supply a JSON array of unique, explicitly selected asset keys")
    assets = [item for item in current["eligible_assets"] if item["asset_key"] in wanted]
    if len(assets) != len(wanted) or not hpc_v2.COLLECTIONS.issuperset(a["collection"] for a in assets):
        raise ValueError("Requested assets differ from the reviewed V2 selection")
    selection = {key: current[key] for key in ("schema_version", "v2_phase", "v2_scope")}
    selection.update(inventories={}, excluded_assets=[], collection_roots={
        col: f"raw/{col}" for col in sorted({row["collection"] for row in assets})
    }, eligible_assets=[
        {**row, "collection_root": f"raw/{row['collection']}"} for row in assets
    ])
    for key in ("v2_load_authorized", "v2_hpc_transfer_authorized", "v2_execution_authorized"):
        selection[key] = False
    if output.exists():
        raise FileExistsError(output)
    hpc_v2.write_json(output, selection)
    print(hpc_v2.file_hash(output), output)


def storage_reserve(pages):
    """Required free bytes after the upload and unpacked source are on disk."""
    return 5 * hpc_v2.GIB + (2 * pages + 64) * hpc_v2.MIB


def decision(selection, approval):
    value = hpc_v2.read_json(approval)
    reviewed = hpc_v2.read_json(selection)
    assets = hpc_v2.approved_assets(reviewed, value, hpc_v2.file_hash(selection))
    if (len(assets) != len(reviewed["eligible_assets"]) or reviewed.get("inventories")
            or reviewed.get("excluded_assets") or any(
                a["collection_root"] != f"raw/{a['collection']}" for a in assets.values()
            )):
        raise ValueError("Supply a portable selection containing exactly the cleared whole assets")
    if value.get("processing_authorized") is not True:
        raise ValueError("Record explicit ENSIA processing authorization for the requested purpose")
    purpose = value.get("purpose", "corpus")
    if purpose not in {"corpus", "quality_smoke"}:
        raise ValueError("Unknown ENSIA approval purpose")
    quality_reference = "quality_smoke_reference" if purpose == "quality_smoke" else "quality_release_reference"
    for field in ("ensia_controls_reference", quality_reference, "artifact_return_reference"):
        if not isinstance(value.get(field), str) or not value[field].strip():
            raise ValueError(f"Missing recorded {field}")
    if not all(isinstance(row.get("source_scope_reference"), str) and row["source_scope_reference"].strip()
               for row in value["transfer_ready_assets"]):
        raise ValueError("Missing asset-level source authorization references")
    sample_pages = value.get("sample_pages")
    if purpose == "quality_smoke":
        if not isinstance(sample_pages, dict) or sample_pages.keys() != assets.keys():
            raise ValueError("Record the authorized physical sample pages for exactly the cleared assets")
        for key, pages in sample_pages.items():
            limit = assets[key]["pages"]
            if (not isinstance(pages, list) or not pages or len(pages) >= limit
                    or any(type(page) is not int or not 1 <= page <= limit for page in pages)
                    or len(set(pages)) != len(pages)):
                raise ValueError(f"Invalid sample pages for {key}")
        page_count = sum(map(len, sample_pages.values()))
    else:
        if "sample_pages" in value:
            raise ValueError("A corpus approval must cover all pages of the cleared assets")
        page_count = sum(item["pages"] for item in assets.values())
    reserve = value.get("estimated_required_free_bytes")
    if type(reserve) is not int or reserve < storage_reserve(page_count):
        raise ValueError("Record at least the required post-unpack run reserve in bytes")
    return assets, reserve, sample_pages


def prepare(args):
    assets, _, _ = decision(args.selection, args.approval)
    previous = [row for path in args.previous for row in hpc_v2.read_json(path)["eligible_assets"]]
    if (set(assets) & {row["asset_key"] for row in previous}
            or {row["sha256"] for row in assets.values()} & {row["sha256"] for row in previous}):
        raise ValueError("The batch overlaps previously completed asset identities or bytes")
    roots = hpc_v2.read_json(args.roots)
    files = {"manifests/reviewed_selection.json": args.selection, "manifests/ensia_transfer_decision.json": args.approval}
    path_map = {}
    for key, asset in assets.items():
        name = portable_path(asset)
        root = Path(roots[asset["collection"]]).resolve(strict=True)
        source = root.joinpath(*asset_parts(asset["asset_path"])).resolve(strict=True)
        if (not source.is_relative_to(root) or source.stat().st_size != asset["bytes"]
                or hpc_v2.file_hash(source) != asset["sha256"] or name in files):
            raise ValueError(f"Invalid source for {key}")
        files[name] = source
        path_map[key] = name
    with TemporaryDirectory() as temporary:
        path = Path(temporary) / "path_map.json"
        hpc_v2.write_json(path, path_map)
        write_archive(args.output, {**files, "manifests/path_map.json": path}, INPUT_CHECKSUMS)


def run(args):
    from ingestion.ensia_setup import TOKENIZER, verify_model
    from ingestion.pharma.hpc_smoke import ocr_dependencies

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.batch_id):
        raise ValueError("Invalid batch ID")
    archive_hash = verify_outer_checksum(args.archive)
    profile = hpc_v2.load_profile(hpc_v2.PROFILE, workers=args.workers)
    runtime = hpc_v2.preflight(profile, hpc_v2.ROOT)
    os.environ.update(hpc_v2.runtime_environment())
    ocr_dependencies(profile, strict=True)
    model = verify_model(download=False)
    workspace = hpc_v2.ROOT.parent
    dest = workspace / "input" / archive_hash
    # Read only metadata to gate extraction of the input ZIP and size the current run.
    from zipfile import ZipFile
    with TemporaryDirectory() as temporary, ZipFile(args.archive) as archive:
        metadata = Path(temporary)
        for name in ("reviewed_selection.json", "ensia_transfer_decision.json"):
            (metadata / name).write_bytes(archive.read(f"manifests/{name}"))
        assets, reserve, sample_pages = decision(metadata / "reviewed_selection.json",
                                                metadata / "ensia_transfer_decision.json")
        expected = {portable_path(item) for item in assets.values()} | {
            "manifests/reviewed_selection.json", "manifests/ensia_transfer_decision.json",
            "manifests/path_map.json", INPUT_CHECKSUMS,
        }
        if set(archive.namelist()) != expected:
            raise ValueError("Archive contains files outside the cleared batch")
    devices = {path.stat().st_dev for path in (workspace, hpc_v2.ROOT)}
    if len(devices) != 1 or (dest.exists() and dest.stat().st_dev not in devices):
        raise ValueError("Use the same persistent volume for inputs, setup and results")
    unpack_verified(args.archive, dest, INPUT_CHECKSUMS, reserve_bytes=reserve)
    selection = dest / "manifests/reviewed_selection.json"
    approval = dest / "manifests/ensia_transfer_decision.json"
    approval_hash = hpc_v2.file_hash(approval)
    if hpc_v2.read_json(dest / "manifests/path_map.json") != {k: portable_path(v) for k, v in assets.items()}:
        raise ValueError("Portable path map differs from the cleared selection")
    if shutil.disk_usage(workspace).free < reserve:
        raise ValueError("Insufficient available storage on the run volume")
    purpose = "quality-smoke" if sample_pages is not None else "batch-128"
    output = hpc_v2.ROOT / "data/ingestion/v2/hpc" / f"{approval_hash}-{purpose}"
    if output.resolve() != output:
        raise ValueError("Run output must be free of symlinks")
    if sample_pages is None:
        subprocess.run([sys.executable, "-m", "ingestion.hpc_v2", "--selection", str(selection),
                        "--approval", str(approval), "--raw-root", str(dest / "raw"),
                        "--tokenizer", str(TOKENIZER), "--workers", str(args.workers), "--gpu-batch-size", "128"],
                       cwd=hpc_v2.ROOT, check=True)
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sample_pages is not None:
            from ingestion.chunking import read_jsonl

            manifest = hpc_v2.prepare_delta(dest / "raw", hpc_v2.read_json(selection),
                                            selection.read_bytes(), assets, output)
            extract, chunk = output / "extract", output / "chunk"
            hpc_v2.extract_delta(manifest, extract, profile, assets, sample_pages=sample_pages)
            hpc_v2.chunk_delta(extract, chunk, TOKENIZER, assets)
            spans = read_jsonl(chunk / "chunk_spans.jsonl")
            hpc_v2.write_json(output / "verification_report.json", {
                "purpose": "quality_smoke", "sample_pages": sample_pages,
                "verified_citation_spans": len(spans), "citation_errors": 0,
                "quality_release_authorized": False,
            })
            hpc_v2.write_json(output / "runtime.json", {
                **runtime, "approval_sha256": approval_hash,
                "selection_sha256": hpc_v2.file_hash(selection),
            })
        hpc_v2.write_json(output / "pinned_model.json", model)
        files = {name: output / name for name in (*RESULT_FILES, "runtime.json", "pinned_model.json")}
        if sample_pages is None:
            files.update({f"embed/{name}": output / "embed" / name for name in EMBED_FILES})
            cold_summary = output / "embed/cold_embedding_summary.json"
            if cold_summary.is_file():
                files["embed/cold_embedding_summary.json"] = cold_summary
        files.update({f"manifests/{name}": dest / "manifests" / name
                      for name in ("path_map.json", "ensia_transfer_decision.json", "checksums.sha256")})
        label = "_quality_smoke" if sample_pages is not None else ""
        result = workspace / f"medquery_v2_{args.batch_id}_{approval_hash[:12]}{label}_results.zip"
        write_archive(result, files, RESULT_CHECKSUMS)
        print(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    pick = sub.add_parser("select")
    for name in ("reviewed", "allowlist", "output"):
        pick.add_argument(f"--{name}", type=Path, required=True)
    build = sub.add_parser("build")
    for name in ("selection", "approval", "roots", "output"):
        build.add_argument(f"--{name}", type=Path, required=True)
    build.add_argument("--previous", type=Path, action="append", default=[])
    execute = sub.add_parser("run")
    execute.add_argument("--archive", type=Path, required=True)
    execute.add_argument("--batch-id", required=True)
    execute.add_argument("--workers", type=int, choices=(2, 3), default=3)
    args = parser.parse_args()
    if hasattr(args, "reviewed"):
        select(args.reviewed, args.allowlist, args.output)
    elif hasattr(args, "roots"):
        prepare(args)
    else:
        run(args)


if __name__ == "__main__":
    main()
