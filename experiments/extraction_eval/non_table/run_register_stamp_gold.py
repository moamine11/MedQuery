import csv
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np


HERE = Path(__file__).resolve().parents[1] / "local" / "non_table_experiment"
LOCAL_ROOT = HERE.parent
TABLE_DIR = LOCAL_ROOT / "table_experiment"
TABLE_MODULE_DIR = HERE.parents[1]
TABLE_ASSET = "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b"
REGISTER_PAGES = (4, 6, 7, 15)
OUTPUT_DIR = HERE / "register_stamp_previews"
SOURCE_ROOT = Path(
    os.environ.get("MEDQUERY_SOURCE_ROOT", str(HERE.parents[4] / "data"))
)

sys.path.insert(0, str(TABLE_MODULE_DIR))
sys.path.insert(0, str(HERE))
import table_experiment as table
import run_lightweight as stamp_utils


def write_csv(path, rows):
    if not rows:
        raise ValueError("No rows to write: {}".format(path))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def arabic_letters(text):
    return sum(
        character.isalpha()
        and (
            0x0600 <= ord(character) <= 0x06FF
            or 0x0750 <= ord(character) <= 0x077F
            or 0x08A0 <= ord(character) <= 0x08FF
            or 0xFB50 <= ord(character) <= 0xFDFF
            or 0xFE70 <= ord(character) <= 0xFEFF
        )
        for character in text
    )


def run_cell_ocr(image, page_id, known_forms):
    prepared = table.remove_red_and_upscale(image, scale=2)
    xs, ys = table.detect_grid_cells(prepared)
    raw_rows = []
    for y0, y1 in zip(ys, ys[1:]):
        cells = [
            table.crop_cell(prepared, x0, y0, x1, y1, padding=4)
            for x0, x1 in zip(xs, xs[1:])
        ]
        raw_rows.append({
            column: table.tesseract_cell(
                cell, column, language="fra+eng", psm=7,
                whitelist_mode="limited",
            )
            for column, cell in zip(table.TABLE_COLUMNS, cells)
        })
    return table.validate_rows(page_id, raw_rows, known_forms)


def score(gold_rows, predicted_rows):
    aligned = table.align_rows_by_identity(gold_rows, predicted_rows)
    matched = sum(row is not None for row in aligned)
    exact = sum(
        row is not None
        and table.normalized(row["cells"]["strength"]["raw"])
        == table.normalized(gold["strength"])
        for gold, row in zip(gold_rows, aligned)
    )
    return {
        "gold_rows": len(gold_rows),
        "rows_aligned_by_row_number_or_code": matched,
        "exact_strength_matches": exact,
        "exact_strength_match_share_of_gold": (
            exact / len(gold_rows) if gold_rows else None
        ),
    }, aligned


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    known_forms = table.clean_form_values()
    gold_by_page = {}
    for row in table.load_gold():
        gold_by_page.setdefault(row["page_id"], []).append(row)
    baseline_by_page = table.load_method_rows("a")
    missing_baseline = [
        "{}:{}".format(TABLE_ASSET, page)
        for page in REGISTER_PAGES
        if "{}:{}".format(TABLE_ASSET, page) not in baseline_by_page
    ]
    if missing_baseline:
        raise FileNotFoundError(
            "Saved Method A baseline is missing pages: {}".format(missing_baseline)
        )
    assets = table.load_assets()
    pdf_path = table.resolve_pdf(TABLE_ASSET, assets, SOURCE_ROOT)
    stored_method_a = {
        row["page_id"]: row
        for row in table.read_jsonl(table.LOCAL_ROOT / "improved_extractions_method_a.jsonl")
    }

    metrics_rows = []
    detailed_rows = []
    arabic_rows = []
    masked_records = []
    for page_number in REGISTER_PAGES:
        page_id = "{}:{}".format(TABLE_ASSET, page_number)
        image_name = "{}_{}.png".format(TABLE_ASSET, page_number)
        image = table.render_page(pdf_path, page_number, scale=2.0)
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        red_mask = cv2.inRange(
            hsv, np.array([0, 70, 50]), np.array([10, 255, 255])
        ) | cv2.inRange(
            hsv, np.array([170, 70, 50]), np.array([180, 255, 255])
        )
        circle_mask, _, circles, rejected = stamp_utils.circular_stamp_mask(red_mask)
        masked_image = cv2.inpaint(image, circle_mask, 3, cv2.INPAINT_TELEA)
        diff = cv2.absdiff(image, masked_image)
        changed_pixels = np.any(diff != 0, axis=2)
        outside_mask_changes = int(np.count_nonzero(changed_pixels & (circle_mask == 0)))
        inside_mask_changes = int(np.count_nonzero(changed_pixels & (circle_mask > 0)))
        mask_pixel_count = int(cv2.countNonZero(circle_mask))

        masked_path = OUTPUT_DIR / (image_name[:-4] + "_circle_masked.png")
        overlay_path = OUTPUT_DIR / (image_name[:-4] + "_circle_mask_overlay.png")
        original_path = OUTPUT_DIR / (image_name[:-4] + "_original.png")
        overlay = image.copy()
        overlay[circle_mask > 0] = (0, 0, 255)
        overlay = cv2.addWeighted(image, 0.68, overlay, 0.32, 0)
        if not cv2.imwrite(str(original_path), image):
            raise RuntimeError("Could not write original image: {}".format(original_path))
        if not cv2.imwrite(str(masked_path), masked_image):
            raise RuntimeError("Could not write masked image: {}".format(masked_path))
        if not cv2.imwrite(str(overlay_path), overlay):
            raise RuntimeError("Could not write overlay image: {}".format(overlay_path))

        gold_rows = sorted(gold_by_page.get(page_id, []), key=lambda row: row["row_index"])
        baseline_rows = baseline_by_page.get(page_id, [])
        if gold_rows:
            baseline_score, baseline_aligned = score(gold_rows, baseline_rows)
        else:
            baseline_aligned = []
            baseline_score = {
                "gold_rows": 0,
                "rows_aligned_by_row_number_or_code": 0,
                "exact_strength_matches": None,
                "exact_strength_match_share_of_gold": None,
            }
        masked_rows = run_cell_ocr(masked_image, page_id, known_forms)
        if gold_rows:
            masked_score, aligned = score(gold_rows, masked_rows)
        else:
            masked_score = {
                "gold_rows": 0,
                "rows_aligned_by_row_number_or_code": 0,
                "exact_strength_matches": None,
                "exact_strength_match_share_of_gold": None,
            }
            aligned = []

        for gold, predicted in zip(gold_rows, aligned):
            gold_position = gold_rows.index(gold)
            baseline_prediction = baseline_aligned[gold_position]
            detailed_rows.append({
                "page_id": page_id,
                "asset_sha256": TABLE_ASSET,
                "physical_page": page_number,
                "gold_row_index": gold["row_index"],
                "gold_row_number": gold["row_number"],
                "gold_code": gold["code"],
                "gold_strength": gold["strength"],
                "baseline_raw_strength": (
                    baseline_prediction["cells"]["strength"]["raw"]
                    if baseline_prediction else ""
                ),
                "circle_mask_aligned_raw_strength": (
                    predicted["cells"]["strength"]["raw"] if predicted else ""
                ),
                "circle_mask_uncertain": (
                    predicted["cells"]["strength"]["uncertain"] if predicted else True
                ),
                "circle_mask_row_aligned": predicted is not None,
                "circle_mask_exact_strength": (
                    predicted is not None
                    and table.normalized(predicted["cells"]["strength"]["raw"])
                    == table.normalized(gold["strength"])
                ),
            })

        old_text = stored_method_a.get(page_id, {}).get("text", "")
        masked_text = "\n".join(row["text"] for row in masked_rows)
        arabic_rows.append({
            "page_id": page_id,
            "asset_sha256": TABLE_ASSET,
            "physical_page": page_number,
            "stored_method_a_output_arabic_letters": arabic_letters(old_text),
            "circle_mask_method_a_output_arabic_letters": arabic_letters(masked_text),
            "circle_count": len(circles),
            "rejected_circle_candidate_count": len(rejected),
        })

        metrics_rows.append({
            "page_id": page_id,
            "asset_sha256": TABLE_ASSET,
            "physical_page": page_number,
            "circle_count": len(circles),
            "rejected_circle_candidate_count": len(rejected),
            "mask_pixel_count": mask_pixel_count,
            "image_pixel_count": int(circle_mask.size),
            "changed_pixels_inside_mask": inside_mask_changes,
            "changed_pixels_outside_mask": outside_mask_changes,
            "outside_mask_unchanged": outside_mask_changes == 0,
            "baseline_gold_rows": baseline_score["gold_rows"],
            "baseline_rows_aligned": baseline_score["rows_aligned_by_row_number_or_code"],
            "baseline_exact_strength_matches": baseline_score["exact_strength_matches"],
            "baseline_exact_strength_share": baseline_score["exact_strength_match_share_of_gold"],
            "circle_gold_rows": masked_score["gold_rows"],
            "circle_rows_aligned": masked_score["rows_aligned_by_row_number_or_code"],
            "circle_exact_strength_matches": masked_score["exact_strength_matches"],
            "circle_exact_strength_share": masked_score["exact_strength_match_share_of_gold"],
            "exact_match_delta": (
                masked_score["exact_strength_matches"] - baseline_score["exact_strength_matches"]
                if gold_rows else None
            ),
            "gold_available": bool(gold_rows),
            "claim_improvement": (
                bool(gold_rows)
                and masked_score["exact_strength_matches"]
                > baseline_score["exact_strength_matches"]
            ),
            "masked_image": str(masked_path),
            "mask_overlay": str(overlay_path),
            "original_image": str(original_path),
        })
        detailed_records = {
            "page_id": page_id,
            "asset_sha256": TABLE_ASSET,
            "physical_page": page_number,
            "circle_candidates": circles,
            "rejected_circle_candidates": rejected,
            "method": "Method A red-pixel whitening and 2x upscale, PSM 7, limited whitelist, 4px crop padding; circle-mask inpainting before Method A preprocessing",
            "status": "unverified",
            "retrieval_eligible": False,
            "rows": masked_rows,
        }
        masked_records.append(detailed_records)

    with (HERE / "register_stamp_mask_cells.jsonl").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        for record in masked_records:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    write_csv(HERE / "register_stamp_gold_summary.csv", metrics_rows)
    write_csv(HERE / "register_stamp_gold_by_row.csv", detailed_rows)
    write_csv(HERE / "register_arabic_character_counts.csv", arabic_rows)
    summary = {
        "method": "Circle-localized red mask, inpaint red pixels only inside accepted circular stamp rings, then Method A cell OCR",
        "baseline": "Saved Method A cell outputs produced from the source PDF rendered at 2x by extract_method_a (red-pixel whitening, 2x upscale, PSM 7, limited whitelist, 4px crop padding). The circle-mask treatment uses the same source-PDF render and Method A preprocessing after inpainting.",
        "pages": metrics_rows,
        "only_pages_with_gold_can_support_strength_accuracy_claims": True,
        "nothing_outside_mask_changed_in_masked_images": all(
            row["outside_mask_unchanged"] for row in metrics_rows
        ),
        "doses_auto_corrected": False,
        "status": "unverified",
        "retrieval_eligible": False,
    }
    (HERE / "register_stamp_gold_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
