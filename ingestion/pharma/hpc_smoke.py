"""Generate and validate a synthetic PDF locally or on an isolated ENSIA workspace."""

import argparse
import fcntl
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

from ingestion import hpc_v2
from ingestion.extraction.config import file_hash, load_profile, local_tools

COLLECTION = "synthetic_phase3"
ASSET_KEY = "medquery-phase3-synthetic"
ASSET_FILE = "phase3-synthetic.pdf"


def synthetic_pdf():
    import pymupdf

    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 80), "1. Rapport de contrôle fictif", fontsize=18)
        for index, text in enumerate((
            "Le document fictif sert à vérifier la conservation des accents français.",
            "Le tableau présente un résultat simulé pour un instrument imaginaire.",
            "Aucune donnée patient ou donnée de médicament ne figure dans ce rapport.",
        )):
            page.insert_text((60, 125 + index * 28), text, fontsize=12)

        page = doc.new_page()
        page.insert_text((60, 80), "Tableau 1. Tableau fictif", fontsize=18)
        for y in (110, 150, 190):
            page.draw_line((60, y), (420, y))
        for x in (60, 300, 420):
            page.draw_line((x, 110), (x, 190))
        for x, y, text in ((70, 136, "Libellé"), (310, 136, "Lecture"),
                            (70, 176, "Capteur fictif"), (310, 176, "5,25")):
            page.insert_text((x, y), text, fontsize=14)
        page = doc.new_page()
        page.insert_text((60, 120), "Contrôle de lecture. Marqueur synthétique.", fontsize=18)
        page.insert_text((60, 170), "Le capteur indique une valeur entièrement fictive.", fontsize=16)
        scan = page.get_pixmap(dpi=200, alpha=False)
        doc.delete_page(2)
        page = doc.new_page()
        page.insert_image(page.rect, pixmap=scan)
        return doc.tobytes(deflate=True, no_new_id=True)


def setup_input(directory):
    payload = synthetic_pdf()
    target = directory / "raw" / COLLECTION
    if target.resolve() != target:
        raise ValueError("Synthetic input directory must be free of symlinks")
    target.mkdir(parents=True, exist_ok=True)
    path = target / ASSET_FILE
    if path.is_symlink():
        raise ValueError("Synthetic input path must be free of symlinks")
    path.write_bytes(payload)
    asset = {
        "asset_key": ASSET_KEY, "record_id": ASSET_KEY, "collection": COLLECTION,
        "collection_root": str(target), "asset_path": ASSET_FILE, "asset_role": "primary",
        "attachment_type": None, "primary_asset_key": ASSET_KEY, "annex_asset_keys": [],
        "language": "fr", "sha256": sha256(payload).hexdigest(), "bytes": len(payload), "pages": 3,
        "v1_scope_bucket": "synthetic", "phase2_classification": "synthetic",
        "target_categories": [], "asset_use_status": "unknown", "document_use_status": "unknown",
    }
    return {"schema_version": 1, "v2_scope": "synthetic_smoke", "eligible_assets": [asset]}


def ocr_dependencies(profile, *, strict):
    tools, versions = local_tools(profile)
    if not tools["tesseract"] or not versions["poppler"]:
        raise ValueError("The synthetic smoke requires local Tesseract and Poppler")
    listed = subprocess.check_output(
        [tools["tesseract"], "--list-langs", "--tessdata-dir", tools["tessdata"]],
        text=True, timeout=15,
    ).splitlines()[1:]
    required = {part for value in profile["ocr_languages"].values() for part in value.split("+")}
    missing = required - set(listed)
    optional = {name: bool(versions.get(name, {}).get("packages")
                           and versions[name]["models"]) for name in ("docling", "paddle")}
    if missing or (strict and not all(optional.values())):
        raise ValueError(f"Missing OCR dependencies. Languages {sorted(missing)}. Optional engines {optional}")
    return {"language_packs": sorted(required), "optional_engines_installed": optional,
            "tesseract": versions["tesseract"], "poppler": versions["poppler"]}


def compare_vectors(cpu_path, cuda_path):
    from ingestion.chunking import read_jsonl

    def by_chunk(path):
        rows = read_jsonl(path / "chunk_embeddings.jsonl")
        result = {row["chunk_id"]: row for row in rows}
        if len(result) != len(rows):
            raise ValueError("Embedding output repeats a chunk identity")
        return result

    cpu, cuda = by_chunk(cpu_path), by_chunk(cuda_path)
    if not cpu or cpu.keys() != cuda.keys():
        raise ValueError("CPU and CUDA evidence differ by chunk identity")
    cosines, maximum_delta = [], 0.0
    for chunk_id, source in cpu.items():
        target = cuda[chunk_id]
        for field in ("model_name", "model_revision", "input_token_count"):
            if source[field] != target[field]:
                raise ValueError(f"CPU/CUDA mismatch for {field}")
        a, b = source["embedding"], target["embedding"]
        if len(a) != 384 or len(b) != 384:
            raise ValueError("Unexpected E5 embedding dimension")
        norms = (math.hypot(*a), math.hypot(*b))
        if any(not math.isfinite(norm) or abs(norm - 1.0) > 1e-5 for norm in norms):
            raise ValueError("CPU/CUDA output contains an invalid embedding norm")
        cosines.append(sum(x * y for x, y in zip(a, b, strict=True)) / math.prod(norms))
        maximum_delta = max(maximum_delta, *(abs(x - y) for x, y in zip(a, b, strict=True)))
    if min(cosines) < 0.9999:
        raise ValueError("CPU/CUDA cosine below 0.9999")
    return {"compared_vectors": len(cosines), "minimum_cosine": min(cosines), "max_absolute_delta": maximum_delta}


def smoke(output, tokenizer, *, workers=3, local_cpu=False):
    from ingestion.chunking import read_jsonl

    if output.is_symlink():
        raise ValueError("Use a dedicated, non-symlink workspace")
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output).free < hpc_v2.GIB:
        raise ValueError("Reserve at least 1 GiB on the smoke output mount")
    if file_hash(tokenizer) != hpc_v2.TOKENIZER_SHA:
        raise ValueError("Tokenizer differs from pinned V1 E5")
    profile = load_profile(hpc_v2.PROFILE, workers=workers)
    runtime = ({"live_ensia_preflight": "skipped_local_cpu"} if local_cpu else
               hpc_v2.preflight(profile, output))
    os.environ.update(hpc_v2.runtime_environment())
    os.environ.pop("MEDQUERY_COLLECTION_ROOTS", None)
    dependencies = ocr_dependencies(profile, strict=not local_cpu)
    with (output / ".phase3-smoke.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        work = output / "synthetic-phase3"
        if work.resolve() != work:
            raise ValueError("Synthetic work directory must be free of symlinks")
        work.mkdir(exist_ok=True)
        selection = setup_input(work)
        asset = selection["eligible_assets"][0]
        encoded = json.dumps(selection, sort_keys=True).encode()
        run_dir = work / f'{asset["sha256"]}-{"cpu" if local_cpu else "cuda"}'
        if run_dir.resolve() != run_dir:
            raise ValueError("Synthetic runner directory must be free of symlinks")
        run_dir.mkdir(exist_ok=True)
        options = argparse.Namespace(raw_root=work / "raw", tokenizer=tokenizer, gpu_batch_size=128)

        def run():
            hpc_v2.run_delta(options, profile, selection, encoded, {ASSET_KEY: asset}, run_dir,
                             device="cpu" if local_cpu else "cuda")

        run()
        first = hpc_v2.read_json(run_dir / "extract" / "summary.json")
        first_embedding = hpc_v2.read_json(run_dir / "embed" / "embedding_summary.json")
        tracked = (run_dir / "chunk" / "chunks.jsonl", run_dir / "embed" / "chunk_embeddings.jsonl")
        hashes = [file_hash(path) for path in tracked]
        run()
        resumed = hpc_v2.read_json(run_dir / "extract" / "summary.json")
        resumed_embedding = hpc_v2.read_json(run_dir / "embed" / "embedding_summary.json")
        pages = read_jsonl(run_dir / "extract" / "pages.jsonl")
        if resumed["reused_pages"] != asset["pages"] or resumed["page_worker_attempts"]:
            raise ValueError("Synthetic extraction did not fully reuse checkpoints")
        if (resumed_embedding["encoded_chunks"]
                or resumed_embedding["reused_cached_chunks"] != first_embedding["total_chunks"]
                or hashes != [file_hash(path) for path in tracked]):
            raise ValueError("Synthetic embedding replay did not reuse the same chunk and vector data")
        scanned = next(page for page in pages if page["physical_page"] == 3)
        if "tesseract" not in scanned["candidates"]:
            raise ValueError("Image-only fixture did not yield an OCR candidate")
        report = {
            "synthetic_sha256": asset["sha256"], "runtime": runtime, "ocr_dependencies": dependencies,
            "profile": {"workers": workers, "threads_per_worker": profile["ocr_workers"],
                        "worker_memory_mib": profile["worker_memory_mib"], "cuda_batch_size": 128},
            "initial_page_attempts": first["page_worker_attempts"], "resumed_pages": resumed["reused_pages"],
            "initial_encoded_chunks": first_embedding["encoded_chunks"],
            "resumed_embedding_chunks": resumed_embedding["reused_cached_chunks"],
            "ocr_candidates": first["engine_candidates"],
            "runner_validation": hpc_v2.read_json(run_dir / "verification_report.json"),
        }
        if not local_cpu:
            cpu_path = run_dir / "embed_cpu"
            subprocess.run([
                sys.executable, "-m", "ingestion.ensia_stages", "embed", "--input", str(run_dir / "chunk"),
                "--output", str(cpu_path), "--model", hpc_v2.MODEL, "--revision", hpc_v2.REVISION,
                "--device", "cpu", "--local-files-only",
            ], cwd=hpc_v2.ROOT, env=hpc_v2.runtime_environment(), check=True)
            report["cpu_cuda_parity"] = compare_vectors(cpu_path, run_dir / "embed")
        else:
            report["cpu_cuda_parity"] = "not_executed_local_cpu"
        hpc_v2.write_json(output / "phase3_synthetic_smoke.json", report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--tokenizer", required=True, type=Path)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--local-cpu", action="store_true")
    args = parser.parse_args()
    if args.workers == 1 and not args.local_cpu:
        parser.error("The ENSIA resource profile uses 2 or 3 workers")
    print(json.dumps(smoke(args.output, args.tokenizer, workers=args.workers, local_cpu=args.local_cpu), indent=2))


if __name__ == "__main__":
    main()
