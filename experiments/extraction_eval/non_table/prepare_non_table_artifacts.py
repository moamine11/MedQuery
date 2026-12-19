import csv
import hashlib
import json
import shutil
import unicodedata
from collections import Counter
from pathlib import Path


LOCAL_ROOT = Path(__file__).resolve().parents[1] / "local"
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "local" / "non_table_experiment"
CORPUS_ROOT = LOCAL_ROOT.parents[2]
PAGES_PATH = CORPUS_ROOT / "core" / "pages.jsonl"
ASSETS_PATH = CORPUS_ROOT / "core" / "assets.jsonl"
SAMPLE_PATH = LOCAL_ROOT / "sample_pages.jsonl"
ANNOTATIONS_PATH = LOCAL_ROOT / "annotations.jsonl"
IMAGE_DIR = LOCAL_ROOT / "table_experiment" / "page_images"
HPC_IMAGE_DIR = OUTPUT_DIR / "hpc_inputs" / "images"

TABLE_ASSET = "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b"
REGISTER_PAGES = {4, 6, 7, 15}
READING_ORDER_PAGES = {
    "1b54dc4862789083dc45ff7a539c7e5366256600bdf477b16d356b9887fa2d13:1":
        "user_requested_english_reading_order",
    "1a3758b65983f3cc60b5bc08ff0582a755022c5efd72879577e4ea43ccf31329:30":
        "user_requested_french_reading_order",
    "5ee831e2a51adf4a11b5cbbfc98d27758760c67ecc5dab63cc73ba31055306e8:15":
        "user_requested_french_reading_order",
    "38bfdfd7dc5542da4d7ffec34d319d4ee0a9e81eef8f6884e69c219ec1c31cb8:10":
        "additional_annotated_two_column_arabic",
    "0edfaa56b17766733fd1607c646b7f44a2a8c0ba5286be8e796acfcc547fda07:213":
        "additional_french_layout_error_non_register",
    "0eaebff5e888df40e18c4d80c988c58de476726e460f0cd793b47b9e55634998:54":
        "additional_french_stamp_and_layout_case_non_register",
}
DIAGRAM_PAGES = {
    "c4b4bd4def975d69b6dfc7ea30fba5cb7d2d73657ab60ce965b7244ee3e1e137:29":
        "French flowchart, page 29",
    "831a0d19bd47854a09e66faa8cac15f95d6587bce99f50c87ef5063520a07b53:32":
        "French treatment algorithm, page 32",
    "bc5492262eb4dcd1c979c19aaeaf14dae66bb6d33216b39f82a4b8448052cd83:39":
        "French treatment decision diagram, page 39",
}


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def page_id_from_row(row):
    return "{}:{}".format(row["asset_sha256"], int(row["physical_page"]))


def script_counts(text):
    counts = Counter()
    for character in text:
        if not character.isalpha():
            continue
        name = unicodedata.name(character, "")
        if name.startswith("ARABIC "):
            counts["arabic"] += 1
        elif name.startswith("LATIN "):
            counts["latin"] += 1
        elif name.startswith("CYRILLIC "):
            counts["cyrillic"] += 1
        elif name.startswith("GREEK "):
            counts["greek"] += 1
        else:
            counts["other"] += 1
    return counts


def dominant_script(counts):
    if not counts:
        return "insufficient_text"
    script, amount = counts.most_common(1)[0]
    if amount / sum(counts.values()) < 0.5:
        return "mixed"
    return script


def page_text(record):
    return record.get("source_text") or record.get("normalized_text") or ""


def source_blocks(record):
    result = []
    for index, block in enumerate(record.get("blocks") or [], start=1):
        text = str(block.get("text") or "").strip()
        if not text:
            continue
        result.append({
            "block_id": block.get("block_key") or "{}:block:{}".format(
                page_id_from_row(record), index
            ),
            "original_order": int(block.get("ordinal") or index),
            "kind": block.get("kind") or "",
            "text": text,
            "bbox": block.get("bbox"),
            "candidate": block.get("candidate") or "",
        })
    return sorted(result, key=lambda block: block["original_order"])


def write_csv(path, rows, fieldnames):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    samples = list(read_jsonl(SAMPLE_PATH))
    annotations = {row["page_id"]: row for row in read_jsonl(ANNOTATIONS_PATH)}
    if len(samples) != 100:
        raise ValueError("Expected 100 saved sample pages; found {}.".format(len(samples)))
    samples_by_id = {page_id_from_row(row): row for row in samples}

    wanted = set(samples_by_id)
    wanted.update(READING_ORDER_PAGES)
    wanted.update(DIAGRAM_PAGES)
    wanted.update(
        "{}:{}".format(TABLE_ASSET, page)
        for page in REGISTER_PAGES
    )
    page_records = {}
    print("Reading selected records from", PAGES_PATH)
    with PAGES_PATH.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            page_id = page_id_from_row(record)
            if page_id in wanted:
                page_records[page_id] = record
                wanted.remove(page_id)
                if not wanted:
                    break
    if wanted:
        raise KeyError("Page records missing from core/pages.jsonl: {}".format(sorted(wanted)))

    wanted_assets = {row["asset_sha256"] for row in samples}
    wanted_assets.update(page_id.split(":", 1)[0] for page_id in READING_ORDER_PAGES)
    wanted_assets.update(page_id.split(":", 1)[0] for page_id in DIAGRAM_PAGES)
    asset_records = {}
    for asset in read_jsonl(ASSETS_PATH):
        if asset.get("sha") in wanted_assets:
            asset_records[asset["sha"]] = asset
            if len(asset_records) == len(wanted_assets):
                break

    page_counts_by_asset = Counter(row["asset_sha256"] for row in samples)
    language_rows = []
    for sample in sorted(samples, key=lambda row: row["page_id"]):
        page_id = page_id_from_row(sample)
        record = page_records[page_id]
        text = page_text(record)
        counts = script_counts(text)
        letter_count = sum(counts.values())
        digit_count = sum(character.isdigit() for character in text)
        alphanumeric_count = letter_count + digit_count
        sample_categories = set(
            (sample.get("stratum") or {}).get("categories") or []
        )
        table_count = len(record.get("tables") or [])
        contains_table = "table" in sample_categories or table_count > 0
        numeric_share = (
            digit_count / alphanumeric_count if alphanumeric_count else 0.0
        )
        numeric_or_table_skip = contains_table or letter_count < 100 or numeric_share >= 0.25
        asset = asset_records.get(sample["asset_sha256"], {})
        language_rows.append({
            "page_id": page_id,
            "asset_sha256": sample["asset_sha256"],
            "physical_page": int(sample["physical_page"]),
            "document_record_id": sample.get("record_id", ""),
            "document_page_count_in_sample": page_counts_by_asset[sample["asset_sha256"]],
            "metadata_language": record.get("language", ""),
            "asset_language_tag": asset.get("language_tag", ""),
            "dominant_script": dominant_script(counts),
            "letter_count": letter_count,
            "digit_count": digit_count,
            "digit_share_of_letters_and_digits": numeric_share,
            "source_table_count": table_count,
            "numeric_or_table_skip": numeric_or_table_skip,
            "true_language": "",
        })
    language_fields = list(language_rows[0])
    write_csv(OUTPUT_DIR / "language_gold_template.csv", language_rows, language_fields)

    reading_rows = []
    reading_source_records = []
    image_manifest = []
    all_hpc_pages = {}
    for page_id, role in list(READING_ORDER_PAGES.items()) + list(DIAGRAM_PAGES.items()):
        record = page_records[page_id]
        sample = samples_by_id.get(page_id, {})
        blocks = source_blocks(record)
        image_name = "{}_{}.png".format(
            record["asset_sha256"], int(record["physical_page"])
        )
        cached_image = IMAGE_DIR / image_name
        if not cached_image.is_file():
            raise FileNotFoundError("Cached page image missing: {}".format(cached_image))
        HPC_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
        copied_image = HPC_IMAGE_DIR / image_name
        shutil.copy2(cached_image, copied_image)
        image_digest = hashlib.sha256(copied_image.read_bytes()).hexdigest()
        image_manifest.append({
            "page_id": page_id,
            "asset_sha256": record["asset_sha256"],
            "physical_page": int(record["physical_page"]),
            "role": role,
            "image_file": "images/" + image_name,
            "image_sha256": image_digest,
        })
        all_hpc_pages[page_id] = {
            "page_id": page_id,
            "asset_sha256": record["asset_sha256"],
            "physical_page": int(record["physical_page"]),
            "source_language_tag": record.get("language", ""),
            "role": role,
        }

        if page_id in READING_ORDER_PAGES:
            source_record = {
                "page_id": page_id,
                "asset_sha256": record["asset_sha256"],
                "physical_page": int(record["physical_page"]),
                "source_language_tag": record.get("language", ""),
                "role": role,
                "contains_tables": bool(record.get("tables")),
                "original_text": page_text(record),
                "original_blocks": blocks,
            }
            reading_source_records.append(source_record)
            for block in blocks:
                reading_rows.append({
                    "page_id": page_id,
                    "asset_sha256": record["asset_sha256"],
                    "physical_page": int(record["physical_page"]),
                    "role": role,
                    "block_id": block["block_id"],
                    "original_order": block["original_order"],
                    "kind": block["kind"],
                    "bbox": json.dumps(block["bbox"], ensure_ascii=False),
                    "block_text": block["text"],
                    "gold_order": "",
                    "review_notes": "",
                })

    reading_fields = [
        "page_id", "asset_sha256", "physical_page", "role", "block_id",
        "original_order", "kind", "bbox", "block_text", "gold_order",
        "review_notes",
    ]
    write_csv(
        OUTPUT_DIR / "reading_order_gold_template.csv",
        reading_rows,
        reading_fields,
    )
    with (OUTPUT_DIR / "reading_order_source_blocks.jsonl").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        for row in reading_source_records:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    diagram_rows = []
    for page_id, role in DIAGRAM_PAGES.items():
        record = page_records[page_id]
        for object_type in ("node", "edge"):
            diagram_rows.append({
                "page_id": page_id,
                "asset_sha256": record["asset_sha256"],
                "physical_page": int(record["physical_page"]),
                "image_file": "images/{}_{}.png".format(
                    record["asset_sha256"], record["physical_page"]
                ),
                "object_type": object_type,
                "gold_id": "",
                "label": "",
                "source_node_id": "",
                "target_node_id": "",
                "relationship": "",
                "branch_label": "",
                "notes": "",
            })
    write_csv(
        OUTPUT_DIR / "diagram_gold_template.csv",
        diagram_rows,
        list(diagram_rows[0]),
    )

    with (OUTPUT_DIR / "hpc_page_manifest.json").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        json.dump(image_manifest, stream, ensure_ascii=False, indent=2)
        stream.write("\n")

    register_rows = []
    for page_number in sorted(REGISTER_PAGES):
        page_id = "{}:{}".format(TABLE_ASSET, page_number)
        record = page_records[page_id]
        sample = samples_by_id.get(page_id, {})
        annotation = annotations.get(page_id, {})
        asset = asset_records.get(TABLE_ASSET, {})
        routing = record.get("routing") or {}
        observations = routing.get("observations") or {}
        text = page_text(record)
        counts = script_counts(text)
        register_rows.append({
            "page_id": page_id,
            "asset_sha256": TABLE_ASSET,
            "physical_page": page_number,
            "asset_language_tag": asset.get("language_tag", ""),
            "page_record_language": record.get("language", ""),
            "sample_metadata_language": sample.get("language", ""),
            "annotation_language": annotation.get("language", ""),
            "routing_observation_language": observations.get("language", ""),
            "routing_observation_arabic_letters": observations.get("arabic_letters", ""),
            "routing_observation_latin_letters": observations.get("latin_letters", ""),
            "stored_text_source": "source_text" if record.get("source_text") else "normalized_text",
            "stored_text_characters": len(text),
            "stored_text_arabic_letters": counts.get("arabic", 0),
            "stored_text_latin_letters": counts.get("latin", 0),
            "routing_route": routing.get("route", ""),
            "selected_candidate": record.get("selected_candidate", ""),
        })
    write_csv(
        OUTPUT_DIR / "register_language_provenance.csv",
        register_rows,
        list(register_rows[0]),
    )

    report = {
        "read_only_language_provenance": {
            "page_language_used_by_audit_sample": "sample_pages rows are built from core page records; the notebook reads page.get('language')",
            "annotation_language_source": "the audit save callback copies the selected sample row language",
            "asset_language_field": "core/assets.jsonl language_tag",
            "register_document_asset_language_tag": asset_records.get(TABLE_ASSET, {}).get("language_tag"),
            "register_pages_page_language": sorted({
                page_records["{}:{}".format(TABLE_ASSET, number)].get("language")
                for number in REGISTER_PAGES
            }),
            "register_pages_routing_observation_language": sorted({
                (page_records["{}:{}".format(TABLE_ASSET, number)].get("routing") or {}).get("observations", {}).get("language")
                for number in REGISTER_PAGES
            }),
            "independent_detector_provenance_confirmed": False,
            "interpretation": (
                "The saved asset tag, page language, sampling metadata, and annotation "
                "all carry ar for the disputed register. Routing observations also "
                "say ar despite zero Arabic letters and thousands of Latin letters. "
                "The inspected notebook consumes the saved field; the upstream code "
                "that initially assigned these fields is not present in this local "
                "inspection, so whether the routing observation independently inferred "
                "language cannot be proven from these records alone."
            ),
        },
        "language_template_rows": len(language_rows),
        "language_template_blank_truth_rows": sum(not row["true_language"] for row in language_rows),
        "reading_order_pages": len(reading_source_records),
        "reading_order_gold_blocks": len(reading_rows),
        "diagram_pages": len(DIAGRAM_PAGES),
        "register_pages_for_language_provenance": len(register_rows),
        "hpc_images_copied": len(image_manifest),
        "heavy_models_run_locally": False,
        "corpus_annotations_pipeline_modified": False,
    }
    with (OUTPUT_DIR / "read_only_findings.json").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "language_template_rows": len(language_rows),
        "reading_order_pages": len(reading_source_records),
        "reading_order_gold_blocks": len(reading_rows),
        "diagram_pages": len(DIAGRAM_PAGES),
        "register_pages": len(register_rows),
        "hpc_images_copied": len(image_manifest),
        "read_only_findings": report["read_only_language_provenance"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    build()
