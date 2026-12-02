"""Run only the reviewed local V2 sample and original synthetic fixtures."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

import pymupdf

from ingestion.chunking import read_jsonl, validate_chunk_citations
from ingestion.extraction.config import ROOT, file_hash
from ingestion.extraction.layout import valid_box
from ingestion.extraction.selection import select_from_manifest, verify_manifest_assets
from ingestion.hpc_v2 import PROFILE, TOKENIZER_SHA, approved_assets

BASE = ROOT / "data/ingestion/v2"
OUTPUT = BASE / "phase2"
ACADEMIC = BASE / "academic-revision"
TOKENIZER = ROOT / "data/ingestion/phase5/tokenizer/tokenizer.json"

# Physical pages reviewed for scope and layout. WHO p3 bears the logo. The
# continuation on p4 and WHO-owned list content on pp8 and 16 are in scope.
REVIEWED = {
    "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b": [1, 2, 3, 4],
    "f055e1b23767b02f7ca3ec4cd8dbe5c3bc8e0cc3eb4e98f396541c4367134157": [1, 2, 3, 4],
    "69daf7c8399b85978ba85e143d3af34e6ccf7f3d493b1e056daa7ef909d64eb2": [4, 8, 16],
    "3dd82f6567f59198b6aeedbfa301c4067e74a8d369679b6189b0b45434b37ad8": [2],
    "de75c633b7fa8be77d5544bd733f2f4eba67ff9d3d2b53aa3221ad7c10dedc5b": [4],
    "a685c2d3fb3f65d31375a5080aa2f11390d01bd40c64c46bf47bbce54c8b3684": [2],
}
SYNTHETIC_COVERAGE = {
    "local-8a8434e952b5.pdf": "French Algerian guideline structure, terminology and footnotes",
    "mq-tg-dz-copd.pdf": "French clinical prose and recommendation reading order",
    "mq-tg-final-fr-guillain-barre.pdf": "French clinical prose, units and negation",
    "American College of Rheumatology_Spondylitis Association of America_Spondyloarth.pdf": "historical clinical layout",
    "2019 Update of the American College of Rheumatology_Spondylitis Association of A.pdf": "corrected and historical text",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_stage(stage, *args):
    subprocess.run([sys.executable, "-m", "ingestion", stage, *map(str, args)], cwd=ROOT, check=True)


def local_manifest():
    source = ACADEMIC / "pdf-delta-selection.json"
    selection = read(source)
    assets = selection["eligible_assets"]
    if len(assets) != 33:
        raise ValueError("Expected the reviewed 33-PDF baseline")
    ready = []
    coverage = []
    for item in assets:
        digest = item["sha256"]
        name = Path(item["asset_path"]).name
        pages = REVIEWED.get(digest)
        scope = item["v2_rights"]["prior"].get("local_extraction", "operation_scope_pending")
        status = "outside_local_sample"
        if pages:
            if scope not in {"allowed", "allowed_private_noncommercial", "allowed_with_attribution"}:
                raise ValueError(f"Reviewed sample scope changed for {name}")
            ready.append({**item, "v2_pilot_only": True, "v2_sample_pages": pages})
            status = "reviewed_local_pages"
        if name in SYNTHETIC_COVERAGE:
            status = "synthetic_proxy"
        coverage.append({
            "asset_key": item["asset_key"], "asset_path": item["asset_path"], "sha256": digest,
            "language": item["language"], "original_pages": item["pages"],
            "local_extraction_scope": scope, "pilot_status": status, "v2_sample_pages": pages or [],
            "synthetic_coverage": SYNTHETIC_COVERAGE.get(name),
        })
    if {item["sha256"] for item in ready} != REVIEWED.keys():
        raise ValueError("A reviewed sample no longer matches the baseline")
    write(OUTPUT / "pilot-coverage.json", {
        "source_selection_sha256": file_hash(source), "assets": coverage,
        "additional_queue": str((ACADEMIC / "candidate-inventory.jsonl").relative_to(ROOT)),
        "transfer_authorized": False, "load_authorized": False,
        "public_redistribution": False, "commercial_use": False,
    })
    return {
        "schema_version": 1, "v2_phase": "2", "v2_scope": "private_local_sample_only",
        "v2_load_authorized": False, "v2_hpc_transfer_authorized": False,
        "eligible_assets": ready,
    }


def fixture_manifest():
    root = OUTPUT / "fixtures"
    root.mkdir(exist_ok=True)
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((56, 86), "1. Évaluation clinique fictive", fontsize=19)
        page.insert_text((56, 125), "Le dossier fictif mentionne une dyspnée et une spirométrie.", fontsize=12)
        page.insert_text((56, 146), "Notation de test : 5,25 mg et 1,5 mmol/L. Ne pas utiliser en clinique.", fontsize=12)
        page.insert_text((56, 210), "2. Suivi fictif", fontsize=19)
        page.insert_text((56, 245), "Le compte rendu décrit aussi la créatininémie et la fréquence respiratoire.", fontsize=12)
        page = doc.new_page()
        page.insert_text((56, 84), "Tableau 1. Valeurs fictives", fontsize=18)
        for y in (110, 145, 180, 215):
            page.draw_line((56, y), (470, y))
        for x in (56, 285, 470):
            page.draw_line((x, 110), (x, 215))
        for y, (name, value) in zip((132, 167, 202), (
            ("Libellé", "Valeur"), ("Marqueur fictif A*", "5,25 mg"), ("Marqueur fictif B", "1,5 mmol/L"),
        )):
            page.insert_text((68, y), name, fontsize=12)
            page.insert_text((295, y), value, fontsize=12)
        page.insert_text((58, 239), "* Note : conserver la virgule décimale.", fontsize=10)
        scan = page.get_pixmap(dpi=200, alpha=False)
        page = doc.new_page()
        page.insert_image(page.rect, pixmap=scan)
        page = doc.new_page()
        page.insert_text((56, 86), "Corrigendum fictif", fontsize=19)
        page.insert_text((56, 125), "Tableau 1, page 2 : lire 5,25 mg à la place de 5,52 mg.", fontsize=12)
        page.insert_text((56, 155), "La négation suivante est importante : ne pas appliquer cette valeur.", fontsize=12)
        doc.set_page_labels([{"startpage": 0, "prefix": "F-", "style": "D", "firstpagenum": 1}])
        doc.save(root / "french.pdf", deflate=True, no_new_id=True)
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((68, 110), "Evaluación clínica ficticia y observación de espirometría.", fontsize=16)
        page.insert_text((68, 149), "El resultado nominal ficticio es 5,25 mg. No usar en clínica.", fontsize=16)
        scan = page.get_pixmap(dpi=180, alpha=False)
        doc.delete_page(0)
        page = doc.new_page()
        page.insert_image(page.rect, pixmap=scan)
        doc.save(root / "spanish.pdf", deflate=True, no_new_id=True)

    assets = []
    for name, language, pages in (("french.pdf", "fr", 4), ("spanish.pdf", "es", 1)):
        path = root / name
        key = f"synthetic-{language}"
        assets.append({
            "asset_key": key, "record_id": key, "primary_asset_key": key, "annex_asset_keys": [],
            "collection": "synthetic", "collection_root": str(root), "asset_path": name,
            "pages": pages, "language": language, "bytes": path.stat().st_size, "sha256": file_hash(path),
            "asset_role": "primary", "document_use_status": "unknown", "asset_use_status": "unknown",
        })
    return {"schema_version": 1, "eligible_assets": assets}


def check_artifacts(extract, chunk, expected):
    pages = read_jsonl(extract / "pages.jsonl")
    chunks = read_jsonl(chunk / "chunks.jsonl")
    observed = Counter((p["asset_key"], p["record_id"], p["asset_sha256"], p["physical_page"]) for p in pages)
    if observed != expected:
        raise ValueError("Unexpected page, record or digest in extraction output")
    issues = validate_chunk_citations(chunks, pages)
    page_map = {(p["asset_key"], p["physical_page"]): p for p in pages}
    blocks = {}
    for page in pages:
        normalized_end = 0
        for segment in page["normalization_map"]:
            a, b = segment["normalized_start"], segment["normalized_end"]
            x, y = segment["source_start"], segment["source_end"]
            if (a != normalized_end or not a < b <= len(page["normalized_text"])
                    or not 0 <= x < y <= len(page["source_text"])
                    or (segment["mode"] == "identity"
                        and page["normalized_text"][a:b] != page["source_text"][x:y])):
                issues.append((page["asset_key"], page["physical_page"], "invalid_normalization_map"))
            normalized_end = b
        if normalized_end != len(page["normalized_text"]):
            issues.append((page["asset_key"], page["physical_page"], "incomplete_normalization_map"))
        for block in page["blocks"]:
            blocks[block["block_key"]] = block
            if (not valid_box(block["bbox"]) or
                    page["source_text"][block["char_start"]:block["char_end"]] != block["text"]):
                issues.append((block["block_key"], "block_geometry_or_source_slice"))
    for item in chunks:
        for span in item["spans"]:
            page = page_map[(item["asset_key"], span["physical_page"])]
            block = blocks.get(span["source_anchor"])
            if (not block or block["status"] != "extracted"
                    or not block["char_start"] <= span["char_start"] < span["char_end"] <= block["char_end"]
                    or span["printed_page_label"] != page["printed_page_label"]):
                issues.append((item["chunk_id"], span["span_no"], "invalid_block_or_page_label"))
    if not chunks or issues:
        raise ValueError(f"Invalid pilot citation output: {issues}")
    summary = read(chunk / "chunk_summary.json")
    if (summary["tokenizer_fingerprint"] != TOKENIZER_SHA[:16] or summary["strategy"] != "section_aware"
            or summary["params"] != {"min_tokens": 300, "target_tokens": 380, "max_tokens": 450, "overlap_tokens": 0}):
        raise ValueError("Chunk representation differs from the ENSIA runner")
    return {
        "pages": [{
            "asset_key": p["asset_key"], "page": p["physical_page"], "label": p["printed_page_label"],
            "status": p["status"], "engine": p["selected_candidate"],
            "ocr_language": p["routing"]["observations"]["language"],
            "table_candidates": len(p["tables"]), "columns": len(p["routing"]["column_boundaries"]) + 1,
            "source_characters": len(p["source_text"]), "normalized_characters": len(p["normalized_text"]),
        } for p in pages],
        "chunks": len(chunks), "spans": summary["total_spans"],
        "tokenizer_fingerprint": summary["tokenizer_fingerprint"], "params": summary["params"],
        "citation_issues": len(issues), "unchunkable_documents": summary["unchunkable_documents_count"],
    }


def main():
    OUTPUT.mkdir(exist_ok=True)
    if file_hash(TOKENIZER) != TOKENIZER_SHA:
        raise ValueError("Missing or incorrect pinned V1 tokenizer")
    approval = read(ACADEMIC / "hpc-transfer-eligibility.json")
    source = ACADEMIC / "pdf-delta-selection.json"
    try:
        approved_assets(read(source), approval, file_hash(source))
    except ValueError as error:
        if approval["transfer_authorized"] or approval["transfer_ready_assets"]:
            raise
        rejection = str(error)
    else:
        raise ValueError("Pending transfer decision unexpectedly passed")
    results = {"pending_transfer_rejection": rejection, "runs": {}}
    for name, manifest in (("real", local_manifest), ("synthetic", fixture_manifest)):
        selection = OUTPUT / f"{name}-sample-selection.json"
        write(selection, manifest())
        verified = verify_manifest_assets(selection)
        if not verified["ok"]:
            raise ValueError(verified["issues"])
        assets, _, _ = select_from_manifest(selection, [], [])
        expected = Counter((a.key, a.record_id, a.sha256, p) for a in assets for p in a.selected_pages)
        extract, chunk = OUTPUT / f"{name}-extract", OUTPUT / f"{name}-chunk"
        run_stage("extract", "--selection-manifest", selection, "--output", extract,
                  "--profile", PROFILE, "--workers", 2, "--resume")
        run_stage("chunk", "--input", extract, "--output", chunk, "--tokenizer", TOKENIZER,
                  "--strategy", "section_aware", "--min-tokens", 300, "--target-tokens", 380, "--max-tokens", 450)
        results["runs"][name] = check_artifacts(extract, chunk, expected)
    write(OUTPUT / "pilot-results.json", results)


if __name__ == "__main__":
    main()
