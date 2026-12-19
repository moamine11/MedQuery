#!/usr/bin/env python3
"""HPC-only diagram extraction. Outputs remain unverified and non-retrievable."""

import argparse
import csv
import hashlib
import json
import os
import re
from pathlib import Path


HERE = Path(__file__).resolve().parents[1] / "local" / "non_table_experiment"
DEFAULT_IMAGE_DIR = HERE / "hpc_inputs" / "images"
DEFAULT_MANIFEST = HERE / "hpc_page_manifest.json"
DEFAULT_OUTPUT = HERE / "diagram_qwen3vl_unverified.jsonl"
DEFAULT_ALIGNMENT = HERE / "diagram_prediction_alignment_template.csv"
MODEL_ID = "Qwen/Qwen3-VL-8B-Instruct"

PROMPT = """Inspect this medical-document diagram as an image. Transcribe visible diagram
elements and relationships only; do not infer missing or implied links. Return exactly one
JSON object with this schema:
{
  "nodes": [
    {"id":"n1","label":"verbatim visible label","type":"box|decision|other",
     "bbox":[x0,y0,x1,y1],"uncertain":true}
  ],
  "edges": [
    {"id":"e1","source":"n1","target":"n2","relationship":"arrow|line|other",
     "branch_label":"verbatim label on branch or empty string","direction":"source_to_target|uncertain",
     "uncertain":true}
  ],
  "notes":"brief visual ambiguity note"
}
Use normalized page coordinates from 0 to 1 for bounding boxes. If arrow direction or
connectivity is unclear, set uncertain=true and direction="uncertain". Preserve accents
and symbols in labels. Do not output prose outside JSON."""


def read_manifest(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def parse_response(text):
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start < 0 or end < start:
        raise ValueError("No JSON object in model response")
    return json.loads(stripped[start:end + 1])


def normalize_prediction(page, response, image_path, raw_response=None, error=None):
    nodes = []
    edges = []
    for index, node in enumerate(response.get("nodes") or [], start=1):
        if not isinstance(node, dict):
            continue
        nodes.append({
            "id": str(node.get("id") or "n{}".format(index)),
            "label": str(node.get("label") or ""),
            "type": str(node.get("type") or "other"),
            "bbox": node.get("bbox"),
            "uncertain": bool(node.get("uncertain", True)),
        })
    for index, edge in enumerate(response.get("edges") or [], start=1):
        if not isinstance(edge, dict):
            continue
        edges.append({
            "id": str(edge.get("id") or "e{}".format(index)),
            "source": str(edge.get("source") or ""),
            "target": str(edge.get("target") or ""),
            "relationship": str(edge.get("relationship") or ""),
            "branch_label": str(edge.get("branch_label") or ""),
            "direction": str(edge.get("direction") or "uncertain"),
            "uncertain": bool(edge.get("uncertain", True)),
        })
    return {
        "page_id": page["page_id"],
        "asset_sha256": page["asset_sha256"],
        "physical_page": page["physical_page"],
        "engine": "Qwen3-VL",
        "model_id": MODEL_ID,
        "image_file": str(image_path),
        "image_sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
        "status": "unverified",
        "retrieval_eligible": False,
        "human_verification_required": True,
        "nodes": nodes,
        "edges": edges,
        "notes": str(response.get("notes") or ""),
        "parse_error": error,
        "raw_response": raw_response,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image-dir", type=Path, default=DEFAULT_IMAGE_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--alignment-template", type=Path, default=DEFAULT_ALIGNMENT)
    parser.add_argument(
        "--model-path",
        type=Path,
        required=True,
        help="Existing local Qwen3-VL checkpoint directory; no model download is performed.",
    )
    args = parser.parse_args()
    if not args.model_path.is_dir():
        raise FileNotFoundError(
            "Local Qwen3-VL model directory does not exist: {}".format(args.model_path)
        )
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    import torch
    from qwen_vl_utils import process_vision_info
    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

    processor = AutoProcessor.from_pretrained(
        str(args.model_path), local_files_only=True
    )
    model = Qwen3VLForConditionalGeneration.from_pretrained(
        str(args.model_path),
        torch_dtype="auto",
        device_map="auto",
        local_files_only=True,
    )
    model.eval()

    manifest = read_manifest(args.manifest)
    pages = [
        row for row in manifest
        if row.get("role") in {
            "French flowchart, page 29",
            "French treatment algorithm, page 32",
            "French treatment decision diagram, page 39",
        }
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    alignment_rows = []
    with args.output.open("w", encoding="utf-8", newline="\n") as output_stream:
        for page in pages:
            image_path = args.image_dir / Path(page["image_file"]).name
            if not image_path.is_file():
                raise FileNotFoundError("Diagram image missing: {}".format(image_path))
            messages = [{
                "role": "user",
                "content": [
                    {"type": "image", "image": str(image_path)},
                    {"type": "text", "text": PROMPT},
                ],
            }]
            prompt = processor.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            image_inputs, video_inputs = process_vision_info(messages)
            inputs = processor(
                text=[prompt],
                images=image_inputs,
                videos=video_inputs,
                padding=True,
                return_tensors="pt",
            ).to(model.device)
            with torch.inference_mode():
                generated = model.generate(**inputs, max_new_tokens=2048)
            generated = generated[:, inputs.input_ids.shape[1]:]
            response_text = processor.batch_decode(
                generated,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=False,
            )[0]
            parse_error = None
            try:
                response = parse_response(response_text)
            except (ValueError, json.JSONDecodeError) as error:
                response = {}
                parse_error = str(error)
            result = normalize_prediction(
                page, response, image_path, response_text, parse_error
            )
            output_stream.write(json.dumps(result, ensure_ascii=False) + "\n")
            for node in result["nodes"]:
                alignment_rows.append({
                    "page_id": page["page_id"],
                    "asset_sha256": page["asset_sha256"],
                    "physical_page": page["physical_page"],
                    "model_node_id": node["id"],
                    "model_node_label": node["label"],
                    "model_node_uncertain": node["uncertain"],
                    "matched_gold_node_id": "",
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
        "Wrote {} unverified diagram records to {}. "
        "They are explicitly not retrieval eligible.".format(len(pages), args.output)
    )


if __name__ == "__main__":
    main()
