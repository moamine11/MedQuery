"""Stage-level checks and recovery for the generated ENSIA smoke fixture."""

import json
from pathlib import Path

from ingestion import hpc_v2
from ingestion.ensia_archive import EMBED_FILES, RESULT_CHECKSUMS, RESULT_FILES, write_archive
from ingestion.pharma.hpc_smoke import ASSET_KEY, setup_input


def generate(work):
    work.mkdir(parents=True, exist_ok=True)
    selection = setup_input(work)
    assets = {ASSET_KEY: selection["eligible_assets"][0]}
    run = hpc_v2.ROOT / "data/ingestion/v2/hpc-smoke" / assets[ASSET_KEY]["sha256"]
    if run.resolve() != run:
        raise ValueError("Use an isolated run directory")
    run.mkdir(parents=True, exist_ok=True)
    manifest = hpc_v2.prepare_delta(work / "raw", selection, json.dumps(selection, sort_keys=True).encode(),
                                    assets, run)
    return run, manifest, assets


def check_ocr(extract):
    from ingestion.chunking import read_jsonl

    pages = read_jsonl(extract / "pages.jsonl")
    scanned = next(page for page in pages if page["physical_page"] == 3)
    evidence = scanned["candidates"].get("tesseract", {})
    words = " ".join(word["text"] for line in evidence.get("lines", []) for word in line)
    if "marqueur synthétique" not in words.casefold():
        raise ValueError("OCR failed to recover the accented French marker on the raster page")
    return {**hpc_v2.read_json(extract / "summary.json"),
            "raster_ocr": {"physical_page": 3, "french_marker_verified": True, **evidence["diagnostics"]}}


def recover(manifest, run, tokenizer, assets, profile, devices, batch, python):
    extract, chunk = run / "extract", run / "chunk"
    tracked = [extract / "pages.jsonl", chunk / "chunks.jsonl", chunk / "chunk_spans.jsonl"]
    tracked.extend(run / folder / "chunk_embeddings.jsonl" for folder in devices)
    before = {path: hpc_v2.file_hash(path) for path in tracked}
    page_checkpoints = sorted((extract / "checkpoints").glob("*.json"))
    if len(page_checkpoints) != assets[ASSET_KEY]["pages"]:
        raise ValueError("Expected exactly one extraction checkpoint per synthetic page")
    # Temporarily hide one page checkpoint to simulate interruption before its commit.
    missing = page_checkpoints[-1]
    parked = missing.with_suffix(".recovery")
    missing.replace(parked)
    try:
        hpc_v2.extract_delta(manifest, extract, profile, assets, python=python)
    finally:
        if missing.exists():
            parked.unlink()
        else:
            parked.replace(missing)
    summary = hpc_v2.read_json(extract / "summary.json")
    if summary["reused_pages"] != len(page_checkpoints) - 1 or not summary["page_worker_attempts"]:
        raise ValueError("Partial extraction recovery did not reuse the expected pages")
    hpc_v2.chunk_delta(extract, chunk, tokenizer, assets, python=python)
    reused = {}
    for folder, device in devices.items():
        output = run / folder
        # Remove only the published synthetic vector file. The committed batch cache survives.
        (output / "chunk_embeddings.jsonl").unlink()
        hpc_v2.embed_delta(chunk, output, device, batch, python=python)
        embed = hpc_v2.read_json(output / "embedding_summary.json")
        if embed["encoded_chunks"] or embed["reused_cached_chunks"] != embed["total_chunks"]:
            raise ValueError(f"Embedding checkpoint replay failed for {device}")
        reused[device] = embed["reused_cached_chunks"]
    if before != {path: hpc_v2.file_hash(path) for path in tracked}:
        raise ValueError("Recovered artifacts differ byte-for-byte")
    return {"reused_pages": summary["reused_pages"], "retried_pages": 1, "reused_embeddings": reused,
            "reproduced_sha256": {p.relative_to(run).as_posix(): digest for p, digest in before.items()}}


def package(run, assets, reports, workspace, devices):
    files = {name: run / name for name in RESULT_FILES}
    for directory in devices:
        for name in (*EMBED_FILES, "verification_report.json"):
            files[f"{directory}/{name}"] = run / directory / name
        cold_summary = run / directory / "cold_embedding_summary.json"
        if cold_summary.is_file():
            files[f"{directory}/cold_embedding_summary.json"] = cold_summary
    for name, report in reports.items():
        source = run / name
        hpc_v2.write_json(source, report)
        files[name] = source
    asset = assets[ASSET_KEY]
    files[f"synthetic/{asset['asset_path']}"] = Path(asset["collection_root"]) / asset["asset_path"]
    output = workspace / "medquery_ensia_synthetic_results.zip"
    write_archive(output, files, RESULT_CHECKSUMS)
    return output
