"""Run the existing ingestion stages on an approved V2 delta in ENSIA Kubeflow."""

import argparse
from collections import Counter
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys

from ingestion.academic_policy import manifest_processing_decision
from ingestion.extraction.config import ROOT, THREAD_VARS, file_hash, load_profile
from ingestion.intake import IntakeError, asset_parts

MODEL = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
TOKENIZER_SHA = "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"
PROFILE = ROOT / "ingestion/extraction/profile_hpc_v2.json"
# Canonical inventory collections, not raw-directory names. Professor-provided
# resources currently resolve to therapeutic_guidelines in the reviewed inventory.
COLLECTIONS = {
    "pharmaceutical_formularies", "therapeutic_guidelines",
    "treatment_protocols", "clinical_protocols_ministry_directives",
}
MIB = 1024**2
GIB = 1024**3


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cgroup_dirs(controller, membership, mounts):
    groups = {names: path for _, names, path in (row.split(":", 2) for row in membership.splitlines())}
    for line in mounts.splitlines():
        before, after = line.split(" - ", 1)
        filesystem, _, options = after.split()
        if filesystem == "cgroup2":
            group = groups.get("")
        elif filesystem == "cgroup" and controller in options.split(","):
            group = next((path for names, path in groups.items() if controller in names.split(",")), None)
        else:
            continue
        if group is None:
            continue
        root, mount = (
            Path(re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), part))
            for part in before.split()[3:5]
        )
        group = Path(group)
        leaf = mount / group.relative_to(root) if group.is_relative_to(root) else mount / group.relative_to("/")
        if not leaf.is_dir():
            continue
        yield leaf
        yield from (parent for parent in leaf.parents if parent.is_relative_to(mount))


def cgroup_limits(membership, mounts, affinity):
    quotas = []
    memory = []
    for directory in cgroup_dirs("cpu", membership, mounts):
        if (directory / "cpu.max").is_file():
            quota, period = (directory / "cpu.max").read_text().split()
            if quota != "max":
                quotas.append(int(quota) / int(period))
        elif (directory / "cpu.cfs_quota_us").is_file():
            quota = int((directory / "cpu.cfs_quota_us").read_text())
            if quota > 0:
                quotas.append(quota / int((directory / "cpu.cfs_period_us").read_text()))
    for directory in cgroup_dirs("memory", membership, mounts):
        if (directory / "memory.max").is_file():
            limit = (directory / "memory.max").read_text().strip()
            if limit != "max":
                memory.append((int(limit), int((directory / "memory.current").read_text())))
        elif (directory / "memory.limit_in_bytes").is_file():
            limit = int((directory / "memory.limit_in_bytes").read_text())
            if limit < 2**60:  # cgroup v1 uses a huge sentinel for an unlimited controller.
                memory.append((limit, int((directory / "memory.usage_in_bytes").read_text())))
    if not quotas or not memory:
        raise ValueError("ENSIA preflight requires measurable cgroup CPU and memory limits")
    return min(affinity, *quotas), min(limit for limit, _ in memory), min(limit - used for limit, used in memory)


def preflight(profile, disk_root):
    membership = Path("/proc/self/cgroup").read_text()
    mounts = Path("/proc/self/mountinfo").read_text()
    affinity = len(os.sched_getaffinity(0))
    cpu, ram, _ = cgroup_limits(membership, mounts, affinity)
    workers = profile["workers"]
    worker_reservation = workers * profile["worker_memory_mib"] * MIB
    if workers * profile["ocr_workers"] + 1 > min(cpu, 4.8):
        raise ValueError(f"{workers} workers plus the coordinator exceed the cgroup CPU quota ({cpu:.2f})")
    if profile["memory_budget_mib"] * MIB > min(ram, int(19.2 * GIB)):
        raise ValueError(f"The worker budget exceeds the cgroup RAM limit ({ram / GIB:.2f} GiB)")
    if not disk_root.is_dir():
        raise ValueError(f"Missing persistent storage directory: {disk_root}")

    import torch

    if torch.__version__ != "2.5.1+cu124" or torch.version.cuda != "12.4" or not torch.cuda.is_available():
        raise ValueError("Expected the ENSIA PyTorch 2.5.1+cu124 CUDA 12.4 runtime")
    device = torch.cuda.get_device_properties(0)
    free, total = torch.cuda.mem_get_info(0)
    if "H100" not in device.name or "3g.47gb" not in device.name:
        raise ValueError(f"Expected the assigned H100 MIG 3g.47gb, found {device.name}")
    # Re-evaluate available cgroup memory after importing PyTorch and initializing CUDA.
    _, _, headroom = cgroup_limits(membership, mounts, affinity)
    if headroom < worker_reservation + 2 * GIB:
        raise ValueError(f"Available cgroup RAM is {headroom / GIB:.2f} GiB, below worker reservations plus 2 GiB headroom")
    return {
        "cgroup_cpu_cores": cpu,
        "cgroup_ram_gib": round(ram / GIB, 2),
        "cgroup_available_ram_gib": round(headroom / GIB, 2),
        "disk_available_gib": round(shutil.disk_usage(disk_root).free / GIB, 2),
        "gpu": device.name,
        "gpu_total_gib": round(total / GIB, 2),
        "gpu_available_gib": round(free / GIB, 2),
        "pytorch": str(torch.__version__),
        "pytorch_cuda": torch.version.cuda,
        "extraction_workers": workers,
        "threads_per_worker": profile["ocr_workers"],
        "concurrent_ocr_limit": workers,
        "worker_memory_mib": profile["worker_memory_mib"],
        "worker_budget_mib": profile["memory_budget_mib"],
    }


def approved_assets(selection, approval, selection_sha):
    if (selection.get("v2_scope") != "future_private_academic_V2_delta"
            or selection.get("v2_phase") not in {"1B", "1-academic-revision"}):
        raise ValueError("Use a reviewed full V2 delta selection")
    if approval.get("transfer_authorized") is not True or approval.get("source_selection_sha256") != selection_sha:
        raise ValueError("ENSIA transfer approval is pending or does not match the reviewed selection digest")
    ready = approval.get("transfer_ready_assets", [])
    approved = {row["asset_key"]: row["sha256"] for row in ready}
    if not approved or len(approved) != len(ready):
        raise ValueError("Provide a nonempty and unique list of assets cleared for ENSIA")
    matches = {}
    batch_auth = selection.get("academic_authorization")
    for item in selection["eligible_assets"]:
        key = item["asset_key"]
        if key not in approved:
            continue
        if (key in matches or not item["record_id"].startswith("MQ-V2-") or item.get("v2_pilot_only") is not False
                or item["collection"] not in COLLECTIONS or item["sha256"] != approved[key]
                or not manifest_processing_decision(item, batch_authorization=batch_auth).eligible
                or item["v2_hpc"]["private_academic_hpc_processing"] != "conditional_private_academic"):
            raise ValueError(f"Outside the approved V2 delta: {key}")
        matches[key] = item
    if len(matches) != len(approved):
        raise ValueError("Transfer approval includes held or unknown assets")
    for item in matches.values():
        required = [item["primary_asset_key"], *item["annex_asset_keys"]]
        if any(key not in matches for key in required):
            raise ValueError(f"Incomplete approved bundle for {item['asset_key']}")
    return matches


def runtime_environment():
    setup = Path(os.environ.get("MEDQUERY_ENSIA_SETUP", ROOT.parent / "setup"))
    settings = {
        "HF_HOME": str(ROOT.parent / "hf_cache"),
        "PHASE3_TESSDATA": str(setup / "tessdata"),
        "PHASE3_DOCLING_PYTHON": str(setup / "docling-venv/bin/python"),
        "PHASE3_DOCLING_MODELS": str(ROOT / "data/ingestion/phase3/setup/docling_models"),
        "PHASE3_PADDLE_PYTHON": str(setup / "paddle-venv/bin/python"),
        "PHASE3_PADDLE_MODELS": str(ROOT / "data/ingestion/phase3/setup/paddle_models"),
        **os.environ,
        "PATH": f"{setup / 'ocr-tools/bin'}:{os.environ.get('PATH', '')}",
        **dict.fromkeys(THREAD_VARS, "1"),
        "TOKENIZERS_PARALLELISM": "false",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True",
    }

    settings.pop("MEDQUERY_COLLECTION_ROOTS", None)
    return settings


def check_pages(pages, assets, *, sample_pages=None):
    expected = Counter(
        (key, item["record_id"], item["sha256"], page)
        for key, item in assets.items()
        for page in (sample_pages[key] if sample_pages is not None else range(1, item["pages"] + 1))
    )
    observed = Counter(
        (page["asset_key"], page["record_id"], page["asset_sha256"], page["physical_page"])
        for page in pages
    )
    if observed != expected:
        raise ValueError("Extraction pages differ from the approved V2 asset identities and page set")
    unreadable = [(page["asset_key"], page["physical_page"]) for page in pages
                  if page["status"] in {"failed", "unreadable"}]
    if unreadable:
        raise ValueError(f"Review failed or unreadable pages before chunking: {unreadable}")


def prepare_delta(raw_root, selection, selection_bytes, assets, run_dir):
    from ingestion.extraction.selection import rebase_selection_manifest, verify_manifest_assets

    raw_root = raw_root.resolve()
    roots = {col: raw_root / col for col in {item["collection"] for item in assets.values()}}
    for item in assets.values():
        root = roots[item["collection"]]
        source = root.joinpath(*asset_parts(item["asset_path"]))
        if not root.resolve().is_relative_to(raw_root) or not source.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Source path escapes the approved raw tree: {item['asset_key']}")

    manifest = run_dir / "hpc_runtime_manifest.json"
    selection_snapshot = run_dir / "reviewed_selection.json"
    selection_snapshot.write_bytes(selection_bytes)
    rebased = rebase_selection_manifest(
        selection_snapshot, manifest, roots, inventories={},
        exclude_asset_keys={item["asset_key"] for item in selection["eligible_assets"]} - assets.keys(),
    )
    if {item["asset_key"] for item in rebased["eligible_assets"]} != assets.keys():
        raise ValueError("Portable selection changed the approved asset set")
    verified = verify_manifest_assets(manifest)
    if not verified["ok"]:
        raise ValueError(f"Approved corpus verification failed: {verified['issues']}")

    for stage in ("extract", "chunk", "embed"):
        directory = run_dir / stage
        if directory.resolve() != directory:
            raise ValueError(f"Run directory must stay within the V2 output root: {directory}")
    return manifest


def run_stage(name, *options, python=sys.executable):
    subprocess.run([str(python), "-m", "ingestion.ensia_stages", name, *map(str, options)],
                   cwd=ROOT, env=runtime_environment(), check=True)


def extract_delta(manifest, output, profile, assets, *, python=sys.executable, sample_pages=None):
    filters = [
        option for key, numbers in (sample_pages or {}).items()
        for option in ("--pages", f"{key}:" + ",".join(map(str, numbers)))
    ]
    run_stage("extract", "--selection-manifest", manifest, "--profile", PROFILE, "--workers", profile["workers"],
              "--resume", "--output", output, *filters, python=python)
    if Path(python) != Path(sys.executable):
        subprocess.run([str(python), "-c", """import json, sys
from pathlib import Path
from ingestion.chunking import read_jsonl
from ingestion.hpc_v2 import check_pages
check_pages(read_jsonl(Path(sys.argv[1])), json.loads(sys.argv[2]), sample_pages=json.loads(sys.argv[3]))""",
                        str(output / "pages.jsonl"), json.dumps(assets), json.dumps(sample_pages)],
                       cwd=ROOT, check=True)
    else:
        from ingestion.chunking import read_jsonl

        check_pages(read_jsonl(output / "pages.jsonl"), assets, sample_pages=sample_pages)


def chunk_delta(extract, output, tokenizer, assets, *, python=sys.executable):
    if file_hash(tokenizer) != TOKENIZER_SHA:
        raise ValueError("Tokenizer does not match the pinned V1 tokenizer SHA-256")
    run_stage("chunk", "--input", extract, "--output", output, "--tokenizer", tokenizer,
              "--strategy", "section_aware", "--min-tokens", 300, "--target-tokens", 380, "--max-tokens", 450,
              python=python)
    if Path(python) != Path(sys.executable):
        subprocess.run([str(python), "-c", """import json, sys
from pathlib import Path
from ingestion.hpc_v2 import verify_chunks
verify_chunks(Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3]))""",
                        str(extract), str(output), json.dumps(assets)], cwd=ROOT, check=True)
    else:
        verify_chunks(extract, output, assets)


def verify_chunks(extract, output, assets):
    from ingestion.chunking import read_jsonl

    pages = read_jsonl(extract / "pages.jsonl")
    chunks = read_jsonl(output / "chunks.jsonl")
    allowed = {(key, item["record_id"], item["sha256"]) for key, item in assets.items()}
    if not chunks or any((c["asset_key"], c["record_id"], c["asset_sha256"]) not in allowed for c in chunks):
        raise ValueError("Chunks are empty or outside the approved V2 delta")
    verify_provenance(pages, chunks, output)
    summary = read_json(output / "chunk_summary.json")
    if (summary["strategy"] != "section_aware" or summary["tokenizer_fingerprint"] != TOKENIZER_SHA[:16]
            or summary["params"] != {"min_tokens": 300, "target_tokens": 380, "max_tokens": 450, "overlap_tokens": 0}):
        raise ValueError("Chunk representation differs from V1")


def verify_provenance(pages, chunks, output):
    from ingestion.chunking import ACCEPTED_KINDS, read_jsonl, validate_chunk_citations

    if issues := validate_chunk_citations(chunks, pages):
        raise ValueError(f"Invalid citation geometry or source offsets: {issues[:10]}")
    page_map, blocks = {}, {}
    for page in pages:
        key = page["asset_key"], page["physical_page"]
        page_map[key] = page
        blocks[key] = {block["block_key"]: block for block in page["blocks"]}
        previous_end = 0
        normalized, source = page["normalized_text"], page["source_text"]
        for segment in page["normalization_map"]:
            start, end = segment["normalized_start"], segment["normalized_end"]
            left, right = segment["source_start"], segment["source_end"]
            if (start != previous_end or not start < end <= len(normalized)
                    or not 0 <= left < right <= len(source)
                    or (segment["mode"] == "identity" and normalized[start:end] != source[left:right])):
                raise ValueError(f"Invalid normalization map: {key}")
            previous_end = end
        if previous_end != len(normalized):
            raise ValueError(f"Incomplete normalization map: {key}")
    flat = []
    for chunk in chunks:
        for span in chunk["spans"]:
            key = chunk["asset_key"], span["physical_page"]
            page = page_map[key]
            block = blocks[key].get(span["source_anchor"])
            if (page["asset_sha256"] != chunk["asset_sha256"] or page["record_id"] != chunk["record_id"]
                    or span["printed_page_label"] != page["printed_page_label"]
                    or not block or block["status"] != "extracted" or block["kind"] not in ACCEPTED_KINDS
                    or not block["char_start"] <= span["char_start"] < span["char_end"] <= block["char_end"]
                    or page["source_text"][block["char_start"]:block["char_end"]] != block["text"]):
                raise ValueError(f"Invalid or held citation source for {chunk['chunk_id']}/{span['span_no']}")
            flat.append({"chunk_id": chunk["chunk_id"], "asset_key": chunk["asset_key"], **span})
    if read_jsonl(output / "chunk_spans.jsonl") != flat:
        raise ValueError("Flattened citation spans differ from the chunk citations")
    return len(flat)


def embed_delta(chunk, output, device, batch_size, *, python=sys.executable):
    run_stage("embed", "--input", chunk, "--output", output, "--model", MODEL,
              "--revision", REVISION, "--device", device, "--gpu-batch-size", batch_size,
              "--no-cpu-fallback", "--local-files-only", python=python)


def verify_delta(manifest, extract, chunk, embeddings, device, report_path):
    from ingestion.chunking import read_jsonl
    from ingestion.embeddings import get_model_spec, validate_vector
    from ingestion.transfer import verify_phase9_outputs

    spec = get_model_spec(MODEL, revision=REVISION)
    model = read_json(embeddings / "embedding_model.json")
    embed = read_json(embeddings / "embedding_summary.json")
    report = verify_phase9_outputs(manifest, extract, chunk, embeddings, expected_model=MODEL)
    report["verified_citation_spans"] = verify_provenance(
        read_jsonl(extract / "pages.jsonl"), read_jsonl(chunk / "chunks.jsonl"), chunk)
    report["expected_model_matches"] = all(model.get(key) == spec[key] for key in (
        "model_name", "model_revision", "dimensions", "distance_metric", "input_profile",
        "model_config_fingerprint", "max_seq_length", "is_external", "pooling", "normalize_embeddings",
        "passage_prefix", "query_prefix"))
    report["gpu_only"] = embed["device"].startswith("cuda") and not embed["cpu_fallback_used"]
    report["requested_device_matches"] = embed["device"].startswith(device) and not embed["cpu_fallback_used"]
    vectors = read_jsonl(embeddings / "chunk_embeddings.jsonl")
    report["token_and_norm_checks_passed"] = all(
        0 < row["input_token_count"] <= spec["max_seq_length"]
        and abs(validate_vector(row["embedding"], spec["dimensions"]) - 1.0) <= 1e-5
        for row in vectors
    ) if report["storage_compatible"] else False
    write_json(report_path, report)
    if not all(report[k] for k in (
        "storage_compatible", "all_pages_complete", "expected_model_matches", "requested_device_matches", "token_and_norm_checks_passed",
    )):
        raise ValueError(f"V2 artifact validation failed. See {report_path}")
    return report


def run_delta(args, profile, selection, selection_bytes, assets, run_dir, *, device="cuda"):
    if device != "cuda" and not (device == "cpu" and selection.get("v2_scope") == "synthetic_smoke"):
        raise ValueError("The V2 runner requires CUDA for approved corpus inputs")
    if file_hash(args.tokenizer) != TOKENIZER_SHA:
        raise ValueError("Tokenizer does not match the pinned V1 tokenizer SHA-256")
    manifest = prepare_delta(args.raw_root, selection, selection_bytes, assets, run_dir)
    extract, chunk, embed = (run_dir / stage for stage in ("extract", "chunk", "embed"))
    extract_delta(manifest, extract, profile, assets)
    chunk_delta(extract, chunk, args.tokenizer, assets)
    embed_delta(chunk, embed, device, args.gpu_batch_size)
    summary = read_json(embed / "embedding_summary.json")
    cold_summary = embed / "cold_embedding_summary.json"
    if (summary["encoded_chunks"] == summary["total_chunks"] and not summary["reused_cached_chunks"]
            and not cold_summary.exists()):
        write_json(cold_summary, summary)
    verify_delta(manifest, extract, chunk, embed, device, run_dir / "verification_report.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=3, choices=(2, 3))
    parser.add_argument("--gpu-batch-size", type=int, default=128, choices=(128, 192, 256))
    parser.add_argument("--preflight", action="store_true", help="Check resources without opening corpus inputs.")
    parser.add_argument("--selection", type=Path, help="Reviewed V2 delta selection.")
    parser.add_argument("--approval", type=Path, help="ENSIA transfer decision tied to the selection hash.")
    parser.add_argument("--raw-root", type=Path, help="Portable input/raw directory holding approved PDFs.")
    parser.add_argument("--tokenizer", type=Path, help="Path to the pinned tokenizer.json.")
    args = parser.parse_args()
    profile = load_profile(PROFILE, workers=args.workers)

    if args.preflight:
        report = preflight(profile, ROOT)
        print(json.dumps({**report, "gpu_batch_size": args.gpu_batch_size}, indent=2))
        return

    if not all((args.selection, args.approval, args.raw_root, args.tokenizer)):
        parser.error("--selection, --approval, --raw-root and --tokenizer are required for execution")

    selection_bytes = args.selection.read_bytes()
    approval_bytes = args.approval.read_bytes()
    selection_sha = sha256(selection_bytes).hexdigest()
    approval_sha = sha256(approval_bytes).hexdigest()
    selection = json.loads(selection_bytes)
    from ingestion.ensia_batch import decision

    assets, _, sample_pages = decision(args.selection, args.approval)
    if sample_pages is not None:
        raise ValueError("A sampled quality-smoke decision cannot authorize a corpus run")
    if file_hash(args.selection) != selection_sha or file_hash(args.approval) != approval_sha:
        raise ValueError("Approved inputs changed during validation")
    report = preflight(profile, ROOT)
    output_root = ROOT / "data/ingestion/v2/hpc"
    run_dir = output_root / f"{approval_sha}-batch-{args.gpu_batch_size}"
    if run_dir.resolve() != run_dir or args.raw_root.resolve().is_relative_to(run_dir):
        raise ValueError("V2 run output must be isolated from inputs and symlinks")
    run_dir.mkdir(parents=True, exist_ok=True)
    with (run_dir / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        write_json(run_dir / "runtime.json", {
            **report, "selection_sha256": selection_sha, "approval_sha256": approval_sha,
            "gpu_batch_size": args.gpu_batch_size,
        })
        run_delta(args, profile, selection, selection_bytes, assets, run_dir)
    print(f"Verified V2 outputs in {run_dir}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, IntakeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
