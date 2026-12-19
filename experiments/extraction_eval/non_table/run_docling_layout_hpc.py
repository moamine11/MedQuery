#!/usr/bin/env python3
"""HPC-only Docling reading-order experiment.

Requires a preinstalled Docling environment and locally provisioned model
artifacts. Offline mode is enabled to prevent model downloads.
"""

import argparse
import csv
import difflib
import json
import os
import re
from pathlib import Path


HERE = Path(__file__).resolve().parents[1] / "local" / "non_table_experiment"
DEFAULT_IMAGE_DIR = HERE / "hpc_inputs" / "images"
DEFAULT_SOURCE_BLOCKS = HERE / "reading_order_source_blocks.jsonl"
DEFAULT_OUTPUT = HERE / "reading_order_layout_unverified.jsonl"
DEFAULT_ALIGNMENT = HERE / "reading_order_alignment_template.csv"


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def normalize_text(value):
    return re.sub(r"\W+", " ", str(value or "").casefold()).strip()


def serializable_bbox(value):
    if value is None:
        return None
    for method_name in ("model_dump", "dict"):
        method = getattr(value, method_name, None)
        if callable(method):
            try:
                return method()
            except TypeError:
                pass
    as_tuple = getattr(value, "as_tuple", None)
    if callable(as_tuple):
        return list(as_tuple())
    return str(value)


def docling_items(document):
    result = []
    for entry in document.iterate_items():
        item = entry[0] if isinstance(entry, tuple) else entry
        text = str(getattr(item, "text", "") or "").strip()
        if not text:
            continue
        provenance = getattr(item, "prov", None) or []
        first_prov = provenance[0] if provenance else None
        bbox = getattr(first_prov, "bbox", None) if first_prov else None
        page_no = getattr(first_prov, "page_no", None) if first_prov else None
        label = getattr(item, "label", None)
        result.append({
            "layout_order_index": len(result),
            "text": text,
            "label": str(label) if label is not None else "",
            "page_no": page_no,
            "bbox": serializable_bbox(bbox),
        })
    return result


def suggest_original_block_matches(layout_blocks, source_blocks):
    unused = {block["block_id"] for block in source_blocks}
    by_id = {block["block_id"]: block for block in source_blocks}
    for layout_block in layout_blocks:
        candidate = None
        best_score = 0.0
        normalized = normalize_text(layout_block["text"])
        if not normalized:
            layout_block["suggested_original_block_id"] = ""
            layout_block["match_similarity"] = 0.0
            continue
        for block_id in unused:
            score = difflib.SequenceMatcher(
                None,
                normalized,
                normalize_text(by_id[block_id]["text"]),
            ).ratio()
            if score > best_score:
                candidate = block_id
                best_score = score
        if candidate is not None and best_score >= 0.45:
            layout_block["suggested_original_block_id"] = candidate
            layout_block["match_similarity"] = best_score
            unused.remove(candidate)
        else:
            layout_block["suggested_original_block_id"] = ""
            layout_block["match_similarity"] = best_score


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image-dir", type=Path, default=DEFAULT_IMAGE_DIR)
    parser.add_argument("--source-blocks", type=Path, default=DEFAULT_SOURCE_BLOCKS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--alignment-template", type=Path, default=DEFAULT_ALIGNMENT)
    artifacts_default = os.environ.get("DOCLING_ARTIFACTS_PATH")
    parser.add_argument(
        "--artifacts-path",
        type=Path,
        default=Path(artifacts_default) if artifacts_default else None,
        help="Existing local Docling model artifacts; no downloads are allowed.",
    )
    args = parser.parse_args()
    if args.artifacts_path is None or not args.artifacts_path.is_dir():
        raise FileNotFoundError(
            "Set --artifacts-path to pre-provisioned Docling models. "
            "This script will not download models."
        )

    os.environ["DOCLING_ARTIFACTS_PATH"] = str(args.artifacts_path.resolve())
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import DocumentConverter

    converter = DocumentConverter(allowed_formats=[InputFormat.IMAGE])
    source_rows = list(read_jsonl(args.source_blocks))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    alignment_rows = []
    with args.output.open("w", encoding="utf-8", newline="\n") as output_stream:
        for source in source_rows:
            image_path = args.image_dir / "{}_{}.png".format(
                source["asset_sha256"], source["physical_page"]
            )
            if not image_path.is_file():
                raise FileNotFoundError("HPC input image missing: {}".format(image_path))
            converted = converter.convert(str(image_path))
            layout_blocks = docling_items(converted.document)
            suggest_original_block_matches(
                layout_blocks, source.get("original_blocks") or []
            )
            record = {
                "page_id": source["page_id"],
                "asset_sha256": source["asset_sha256"],
                "physical_page": source["physical_page"],
                "engine": "docling",
                "status": "unverified",
                "retrieval_eligible": False,
                "source_language_tag": source.get("source_language_tag"),
                "original_text": source.get("original_text", ""),
                "original_blocks": source.get("original_blocks") or [],
                "layout_blocks": layout_blocks,
                "text": "\n\n".join(block["text"] for block in layout_blocks),
            }
            output_stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            for block in layout_blocks:
                alignment_rows.append({
                    "page_id": source["page_id"],
                    "asset_sha256": source["asset_sha256"],
                    "physical_page": source["physical_page"],
                    "layout_order_index": block["layout_order_index"],
                    "layout_text": block["text"],
                    "suggested_original_block_id": block["suggested_original_block_id"],
                    "match_similarity": block["match_similarity"],
                    "confirmed_original_block_id": "",
                    "review_notes": "",
                })

    if alignment_rows:
        with args.alignment_template.open(
            "w", encoding="utf-8-sig", newline=""
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=list(alignment_rows[0]))
            writer.writeheader()
            writer.writerows(alignment_rows)
    print(
        "Wrote unverified layout predictions to {}. "
        "Review confirmed_original_block_id before evaluating.".format(args.output)
    )


if __name__ == "__main__":
    main()
