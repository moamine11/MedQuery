import csv
import difflib
import html
import json
import re
import subprocess
import unicodedata
from pathlib import Path

import cv2
import numpy as np


LOCAL_ROOT = Path(__file__).resolve().parents[1] / "local"
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "local" / "non_table_experiment"
IMAGE_DIR = LOCAL_ROOT / "table_experiment" / "page_images"
ANNOTATIONS_PATH = LOCAL_ROOT / "annotations.jsonl"
SAMPLE_PATH = LOCAL_ROOT / "sample_pages.jsonl"
SIDE_BY_SIDE_PATH = LOCAL_ROOT / "table_experiment" / "side_by_side.html"
TESSERACT_EXE = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
TESSDATA_DIR = LOCAL_ROOT / "table_experiment" / "tessdata"

PREVIOUS_TABLE_ASSET = "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b"
PREVIOUS_TABLE_PAGES = {4, 6, 7, 15}

LANGUAGE_CASES = {
    "38bfdfd7dc5542da4d7ffec34d319d4ee0a9e81eef8f6884e69c219ec1c31cb8:10":
        "Annotated two-column Arabic page; original note says columns merge.",
    "c4b4bd4def975d69b6dfc7ea30fba5cb7d2d73657ab60ce965b7244ee3e1e137:29":
        "French diagram page; annotation says diagram structure was not read.",
    "831a0d19bd47854a09e66faa8cac15f95d6587bce99f50c87ef5063520a07b53:32":
        "French flowchart page; annotation says diagram structure was not read.",
    "bc5492262eb4dcd1c979c19aaeaf14dae66bb6d33216b39f82a4b8448052cd83:39":
        "French diagram page; annotation reports incorrect diagram reading.",
    "1b54dc4862789083dc45ff7a539c7e5366256600bdf477b16d356b9887fa2d13:1":
        "English out-of-scope language control; image is an infographic, not a column-text test.",
    "0eaebff5e888df40e18c4d80c988c58de476726e460f0cd793b47b9e55634998:54":
        "French text page with two red stamps; stamp-language stress case.",
    "4c27b06804176017594d5410a5ed615a1c1e2c5b76fa53f241f246e4d4aa0dc8:81":
        "Good French control with red printed headings and markers, but no stamp.",
}

MANUAL_LANGUAGE_LABELS = {
    "38bfdfd7dc5542da4d7ffec34d319d4ee0a9e81eef8f6884e69c219ec1c31cb8:10": "ar",
    "c4b4bd4def975d69b6dfc7ea30fba5cb7d2d73657ab60ce965b7244ee3e1e137:29": "fr",
    "831a0d19bd47854a09e66faa8cac15f95d6587bce99f50c87ef5063520a07b53:32": "fr",
    "bc5492262eb4dcd1c979c19aaeaf14dae66bb6d33216b39f82a4b8448052cd83:39": "fr",
    "1b54dc4862789083dc45ff7a539c7e5366256600bdf477b16d356b9887fa2d13:1": "en",
    "0eaebff5e888df40e18c4d80c988c58de476726e460f0cd793b47b9e55634998:54": "fr",
    "4c27b06804176017594d5410a5ed615a1c1e2c5b76fa53f241f246e4d4aa0dc8:81": "fr",
}

STAMP_TEST_PAGES = {
    "0eaebff5e888df40e18c4d80c988c58de476726e460f0cd793b47b9e55634998:54":
        "stamp_target",
    "4c27b06804176017594d5410a5ed615a1c1e2c5b76fa53f241f246e4d4aa0dc8:81":
        "red_text_control",
}

CANDIDATE_PAGE_NOTES = {
    "method_a_stamp": {
        "non_table_candidate_found_in_cached_images": True,
        "selected_target_page": (
            "0eaebff5e888df40e18c4d80c988c58de476726e460f0cd793b47b9e55634998:54"
        ),
        "selected_control_page": (
            "4c27b06804176017594d5410a5ed615a1c1e2c5b76fa53f241f246e4d4aa0dc8:81"
        ),
        "visually_confirmed_stamp_pages_excluded_as_prior_table_targets": [
            "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:4",
            "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:6",
            "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:7",
            "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:15",
        ],
        "screening_scope": "31 cached page images; not all 100 annotated pages",
        "note": (
            "High red-pixel area is not sufficient to classify a stamp; colored "
            "maps, headings, and diagrams also trigger the screen. Page 54 is a "
            "French text page with stamps; page 81 is a red-text control."
        ),
    },
    "method_b_language": {
        "known_mismatch_note_page_excluded_from_non_table_tests": (
            "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:4"
        ),
        "known_mismatch_note": (
            "The annotation says French text was tagged Arabic, but this is a "
            "previous table page and the annotation language is copied from "
            "corpus metadata rather than independently verified."
        ),
        "candidate_pages": list(LANGUAGE_CASES),
        "corpus_language_tags_are_independent_ground_truth": False,
        "baseline_labels_are_visually_reviewed": True,
    },
    "method_c_reading_order": {
        "candidate_pages": [
            {
                "page_id": (
                    "38bfdfd7dc5542da4d7ffec34d319d4ee0a9e81eef8f6884e69c219ec1c31cb8:10"
                ),
                "reason": "Annotated Arabic page with two columns reported merged.",
            }
        ],
        "note": (
            "No confirmed non-table French multi-column case is identified yet; "
            "page 1 is an infographic rather than normal multi-column prose."
        ),
    },
    "method_d_diagrams": {
        "candidate_pages": [
            "c4b4bd4def975d69b6dfc7ea30fba5cb7d2d73657ab60ce965b7244ee3e1e137:29",
            "831a0d19bd47854a09e66faa8cac15f95d6587bce99f50c87ef5063520a07b53:32",
            "bc5492262eb4dcd1c979c19aaeaf14dae66bb6d33216b39f82a4b8448052cd83:39",
        ],
        "reason": (
            "Annotated French diagram pages; cached images show labels and "
            "arrows/connections."
        ),
    },
}


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def load_metadata():
    samples = {row["page_id"]: row for row in read_jsonl(SAMPLE_PATH)}
    annotations = {row["page_id"]: row for row in read_jsonl(ANNOTATIONS_PATH)}
    return samples, annotations


def screen_red_pixels(samples, annotations):
    rows = []
    for image_path in sorted(IMAGE_DIR.glob("*.png")):
        try:
            asset_sha256, page_text = image_path.stem.rsplit("_", 1)
            physical_page = int(page_text)
        except ValueError:
            continue

        page_id = f"{asset_sha256}:{physical_page}"
        image = cv2.imread(str(image_path))
        if image is None:
            raise RuntimeError(f"Could not read page image: {image_path}")

        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        red_mask = cv2.inRange(
            hsv, np.array([0, 70, 50]), np.array([10, 255, 255])
        ) | cv2.inRange(
            hsv, np.array([170, 70, 50]), np.array([180, 255, 255])
        )
        component_count, _, stats, _ = cv2.connectedComponentsWithStats(
            red_mask, connectivity=8
        )
        component_areas = [
            int(stats[index, cv2.CC_STAT_AREA])
            for index in range(1, component_count)
            if stats[index, cv2.CC_STAT_AREA] >= 20
        ]
        sample = samples.get(page_id, {})
        annotation = annotations.get(page_id, {})
        total_pixels = int(red_mask.size)
        red_pixels = int(cv2.countNonZero(red_mask))
        rows.append({
            "page_id": page_id,
            "asset_sha256": asset_sha256,
            "physical_page": physical_page,
            "source_language_tag": sample.get("language", ""),
            "annotation_quality": annotation.get("text_quality", ""),
            "error_categories": "|".join(annotation.get("error_categories") or []),
            "red_pixel_count": red_pixels,
            "red_pixel_share": red_pixels / total_pixels if total_pixels else 0.0,
            "largest_red_component_pixels": max(component_areas, default=0),
            "red_components_at_least_20_pixels": len(component_areas),
            "previous_table_target": (
                asset_sha256 == PREVIOUS_TABLE_ASSET
                and physical_page in PREVIOUS_TABLE_PAGES
            ),
            "classification": "screen_only_visual_review_required",
            "image_file": image_path.name,
        })

    rows.sort(key=lambda row: row["red_pixel_count"], reverse=True)
    return rows


def write_red_contact_sheet(rows):
    columns = 4
    tile_width = 320
    tile_height = 380
    thumbnail_width = 300
    thumbnail_height = 340
    row_count = (len(rows) + columns - 1) // columns
    sheet = np.full(
        (row_count * tile_height, columns * tile_width, 3), 255, dtype=np.uint8
    )
    for index, row in enumerate(rows):
        image = cv2.imread(str(IMAGE_DIR / row["image_file"]))
        height, width = image.shape[:2]
        scale = min(thumbnail_width / width, thumbnail_height / height)
        resized = cv2.resize(
            image,
            (max(1, int(width * scale)), max(1, int(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
        column = index % columns
        line = index // columns
        x = column * tile_width
        y = line * tile_height
        cv2.putText(
            sheet,
            "{} {} {} {}".format(
                row["physical_page"],
                row["source_language_tag"],
                row["annotation_quality"],
                row["asset_sha256"][:8],
            ),
            (x + 6, y + 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            (0, 0, 0),
            1,
            cv2.LINE_AA,
        )
        image_x = x + (tile_width - resized.shape[1]) // 2
        image_y = y + 28
        sheet[
            image_y:image_y + resized.shape[0],
            image_x:image_x + resized.shape[1],
        ] = resized
    output_path = OUTPUT_DIR / "stamp_red_screen_contact_sheet.png"
    if not cv2.imwrite(str(output_path), sheet):
        raise RuntimeError(f"Could not write contact sheet: {output_path}")


def run_tesseract(image_path):
    command = [
        str(TESSERACT_EXE),
        str(image_path),
        "stdout",
        "--tessdata-dir",
        str(TESSDATA_DIR),
        "-l",
        "fra+eng",
        "--psm",
        "3",
    ]
    result = subprocess.run(
        command,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        raise RuntimeError(
            "Tesseract failed for {} (exit {}): {}".format(
                image_path, result.returncode, result.stderr.strip()
            )
        )
    return result.stdout.strip()


def script_profile(text):
    arabic_letters = sum(is_arabic_letter(character) for character in text)
    latin_letters = sum(is_latin_letter(character) for character in text)
    total_letters = sum(character.isalpha() for character in text)
    if total_letters < 30:
        prediction = "insufficient_text"
    elif arabic_letters / total_letters >= 0.5:
        prediction = "Arabic-script-dominant"
    elif latin_letters / total_letters >= 0.5:
        prediction = "Latin-script-dominant"
    else:
        prediction = "mixed-or-other-script"
    return {
        "letter_count": total_letters,
        "arabic_letter_count": arabic_letters,
        "latin_letter_count": latin_letters,
        "arabic_share_of_letters": (
            arabic_letters / total_letters if total_letters else 0.0
        ),
        "latin_share_of_letters": (
            latin_letters / total_letters if total_letters else 0.0
        ),
        "baseline_script_prediction": prediction,
    }


def circular_stamp_mask(red_mask):
    circles = cv2.HoughCircles(
        red_mask,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=100,
        param1=100,
        param2=28,
        minRadius=18,
        maxRadius=100,
    )
    localized_mask = np.zeros_like(red_mask)
    circle_records = []
    rejected_candidates = []
    if circles is not None:
        for center_x, center_y, radius in np.round(circles[0]).astype(int):
            angles = np.linspace(0, 2 * np.pi, 720, endpoint=False)
            ring_samples = []
            for ring_radius in range(max(1, int(radius) - 3), int(radius) + 4):
                sample_x = np.clip(
                    np.round(center_x + ring_radius * np.cos(angles)).astype(int),
                    0,
                    red_mask.shape[1] - 1,
                )
                sample_y = np.clip(
                    np.round(center_y + ring_radius * np.sin(angles)).astype(int),
                    0,
                    red_mask.shape[0] - 1,
                )
                ring_samples.append(red_mask[sample_y, sample_x] > 0)
            ring_coverage = float(np.logical_or.reduce(ring_samples).mean())
            circle_record = {
                "center_x": int(center_x),
                "center_y": int(center_y),
                "radius": int(radius),
                "red_ring_coverage": ring_coverage,
            }
            if ring_coverage < 0.3:
                rejected_candidates.append(circle_record)
                continue
            cv2.circle(
                localized_mask,
                (int(center_x), int(center_y)),
                int(radius + 2),
                255,
                thickness=-1,
            )
            circle_records.append(circle_record)
    return (
        cv2.bitwise_and(red_mask, localized_mask),
        localized_mask,
        circle_records,
        rejected_candidates,
    )


def red_mask_overlay(image, mask):
    overlay = image.copy()
    overlay[mask > 0] = (0, 0, 255)
    return cv2.addWeighted(image, 0.68, overlay, 0.32, 0)


def run_stamp_ocr_comparison(samples, annotations):
    html_text = SIDE_BY_SIDE_PATH.read_text(encoding="utf-8")
    output_dir = OUTPUT_DIR / "stamp_previews"
    output_dir.mkdir(parents=True, exist_ok=True)
    detailed_rows = []
    summary_rows = []
    script_rows = []

    for page_id, role in STAMP_TEST_PAGES.items():
        sample = samples.get(page_id)
        if sample is None:
            raise KeyError(f"Stamp-test page is not in the saved sample: {page_id}")
        annotation = annotations.get(page_id, {})
        image_path = IMAGE_DIR / "{}_{}.png".format(
            sample["asset_sha256"], sample["physical_page"]
        )
        image = cv2.imread(str(image_path))
        if image is None:
            raise RuntimeError(f"Could not read stamp-test image: {image_path}")

        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        red_mask = cv2.inRange(
            hsv, np.array([0, 70, 50]), np.array([10, 255, 255])
        ) | cv2.inRange(
            hsv, np.array([170, 70, 50]), np.array([180, 255, 255])
        )
        circle_mask, circle_roi, circles, rejected_circles = circular_stamp_mask(red_mask)
        soft_red_mask = cv2.inRange(
            hsv, np.array([0, 25, 40]), np.array([10, 255, 255])
        ) | cv2.inRange(
            hsv, np.array([170, 25, 40]), np.array([180, 255, 255])
        )
        variants = [
            ("all_red_pixels", red_mask, "HSV red pixels; Telea inpaint radius 3"),
            (
                "circle_localized",
                circle_mask,
                "Hough-circle-localized HSV red pixels; Telea inpaint radius 3",
            ),
            (
                "circle_soft_red",
                cv2.bitwise_and(soft_red_mask, circle_roi),
                "Hough-circle-localized red pixels with saturation >= 25; "
                "Telea inpaint radius 3",
            ),
        ]

        output_stem = "{}_{}".format(
            sample["asset_sha256"], sample["physical_page"]
        )
        original_extraction = extract_original_text(page_id, html_text)
        raw_ocr = run_tesseract(image_path)
        total_pixels = int(red_mask.size)
        variants_output = {}
        summary_row = {
            "page_id": page_id,
            "asset_sha256": sample["asset_sha256"],
            "physical_page": int(sample["physical_page"]),
            "source_language_tag": sample.get("language", ""),
            "role": role,
            "tesseract_language": "fra+eng",
            "tesseract_psm": 3,
            "annotation_quality": annotation.get("text_quality", ""),
            "accepted_circle_count": len(circles),
            "rejected_circle_count": len(rejected_circles),
        }
        for variant_name, mask, method in variants:
            cleaned = cv2.inpaint(image, mask, 3, cv2.INPAINT_TELEA)
            cleaned_path = output_dir / (
                output_stem + "_" + variant_name + "_cleaned.png"
            )
            overlay_path = output_dir / (
                output_stem + "_" + variant_name + "_overlay.png"
            )
            if not cv2.imwrite(str(cleaned_path), cleaned):
                raise RuntimeError(f"Could not write cleaned image: {cleaned_path}")
            if not cv2.imwrite(
                str(overlay_path), red_mask_overlay(image, mask)
            ):
                raise RuntimeError(f"Could not write mask overlay: {overlay_path}")
            cleaned_ocr = run_tesseract(cleaned_path)
            change_ratio = 1.0 - difflib.SequenceMatcher(
                None, raw_ocr, cleaned_ocr
            ).ratio()
            mask_pixels = int(cv2.countNonZero(mask))
            variants_output[variant_name] = {
                "method": method,
                "mask_pixel_count": mask_pixels,
                "mask_pixel_share": (
                    mask_pixels / total_pixels if total_pixels else 0.0
                ),
                "cleaned_tesseract_text": cleaned_ocr,
                "ocr_text_change_ratio": change_ratio,
                "cleaned_image": str(cleaned_path),
                "mask_overlay": str(overlay_path),
            }
            summary_row[variant_name + "_mask_pixels"] = mask_pixels
            summary_row[variant_name + "_mask_share"] = (
                mask_pixels / total_pixels if total_pixels else 0.0
            )
            summary_row[variant_name + "_cleaned_ocr_characters"] = len(cleaned_ocr)
            summary_row[variant_name + "_ocr_text_change_ratio"] = change_ratio
            for text_variant, text in (
                ("tesseract_raw", raw_ocr),
                ("tesseract_" + variant_name, cleaned_ocr),
            ):
                profile = script_profile(text)
                manual_label = MANUAL_LANGUAGE_LABELS[page_id]
                expected_script = (
                    "Arabic-script-dominant"
                    if manual_label == "ar"
                    else "Latin-script-dominant"
                )
                script_rows.append({
                    "page_id": page_id,
                    "asset_sha256": sample["asset_sha256"],
                    "physical_page": int(sample["physical_page"]),
                    "source_language_tag": sample.get("language", ""),
                    "manual_language_label": manual_label,
                    "language_label_basis": "visual inspection of page image",
                    "script_level_correct": (
                        profile["baseline_script_prediction"] == expected_script
                    ),
                    "role": role,
                    "ocr_variant": text_variant,
                    **profile,
                })

        detailed_rows.append({
            **summary_row,
            "original_extraction": original_extraction,
            "raw_tesseract_text": raw_ocr,
            "circular_stamp_candidates": circles,
            "rejected_circle_candidates": rejected_circles,
            "variants": variants_output,
            "requires_human_review": True,
        })
        summary_rows.append(summary_row)

    with (OUTPUT_DIR / "stamp_ocr_comparison.jsonl").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        for row in detailed_rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    write_csv(OUTPUT_DIR / "stamp_ocr_summary.csv", summary_rows)
    write_csv(OUTPUT_DIR / "language_stamp_effect.csv", script_rows)
    return summary_rows


def extract_original_text(page_id, html_text):
    pattern = (
        r"<section><h2>" + re.escape(page_id)
        + r"</h2>.*?<pre><b>Original extraction</b>(.*?)</pre>"
    )
    match = re.search(pattern, html_text, flags=re.DOTALL)
    if not match:
        raise KeyError(f"Original extraction not found in side-by-side HTML: {page_id}")
    return html.unescape(match.group(1)).strip()


def is_arabic_letter(character):
    codepoint = ord(character)
    in_arabic_block = (
        0x0600 <= codepoint <= 0x06FF
        or 0x0750 <= codepoint <= 0x077F
        or 0x08A0 <= codepoint <= 0x08FF
        or 0xFB50 <= codepoint <= 0xFDFF
        or 0xFE70 <= codepoint <= 0xFEFF
    )
    return in_arabic_block and character.isalpha()


def is_latin_letter(character):
    return (
        character.isalpha()
        and unicodedata.name(character, "").startswith("LATIN ")
    )


def language_script_baseline(samples, annotations):
    html_text = SIDE_BY_SIDE_PATH.read_text(encoding="utf-8")
    rows = []
    detailed_rows = []
    for page_id, note in LANGUAGE_CASES.items():
        sample = samples.get(page_id)
        if sample is None:
            raise KeyError(f"Candidate page is not in the saved sample: {page_id}")
        annotation = annotations.get(page_id, {})
        text = extract_original_text(page_id, html_text)
        manual_label = MANUAL_LANGUAGE_LABELS[page_id]
        expected_script = (
            "Arabic-script-dominant"
            if manual_label == "ar"
            else "Latin-script-dominant"
        )
        profile = script_profile(text)
        row = {
            "page_id": page_id,
            "asset_sha256": sample["asset_sha256"],
            "physical_page": int(sample["physical_page"]),
            "source_language_tag": sample.get("language", ""),
            "manual_language_label": manual_label,
            "language_label_basis": "visual inspection of page image",
            "annotation_quality": annotation.get("text_quality", ""),
            "original_text_characters": len(text),
            "language_ground_truth_verified": True,
            "script_level_correct": (
                profile["baseline_script_prediction"] == expected_script
            ),
            "baseline_note": note,
            **profile,
        }
        rows.append({key: value for key, value in row.items() if key != "baseline_note"})
        detailed_rows.append({**row, "original_text": text})
    return rows, detailed_rows


def write_csv(path, rows):
    if not rows:
        raise ValueError(f"No rows to write to {path}")
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    samples, annotations = load_metadata()

    red_rows = screen_red_pixels(samples, annotations)
    write_csv(OUTPUT_DIR / "stamp_red_pixel_screening.csv", red_rows)
    write_red_contact_sheet(red_rows)

    language_rows, detailed_rows = language_script_baseline(samples, annotations)
    write_csv(OUTPUT_DIR / "language_script_baseline.csv", language_rows)
    with (OUTPUT_DIR / "language_script_baseline.jsonl").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        for row in detailed_rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    stamp_rows = run_stamp_ocr_comparison(samples, annotations)

    summary = {
        "stage": "lightweight_no_download_screening",
        "annotated_pages": len(annotations),
        "page_images_screened": len(red_rows),
        "red_pixel_screening_is_not_stamp_classification": True,
        "non_table_stamp_page_found_in_cached_images": True,
        "stamp_before_after_ocr_comparison_run": True,
        "stamp_target_page_id": (
            "0eaebff5e888df40e18c4d80c988c58de476726e460f0cd793b47b9e55634998:54"
        ),
        "red_text_control_page_id": (
            "4c27b06804176017594d5410a5ed615a1c1e2c5b76fa53f241f246e4d4aa0dc8:81"
        ),
        "language_pages_screened": len(language_rows),
        "language_predictions_are_script_only": True,
        "language_labels_visually_reviewed": True,
        "corpus_language_tag_is_ground_truth": False,
        "script_level_correct": sum(row["script_level_correct"] for row in language_rows),
        "script_level_accuracy": (
            sum(row["script_level_correct"] for row in language_rows) / len(language_rows)
            if language_rows else None
        ),
        "script_level_accuracy_is_not_language_id_accuracy": True,
        "french_versus_english_distinguished": False,
        "mixed_or_insufficient_language_examples_available": False,
        "no_ocr_rerun_outside_stamp_target_and_control": True,
        "ocr_text_change_is_not_accuracy": True,
        "global_red_mask_damaged_red_text_control": True,
        "circle_filter_preserved_red_text_control": True,
        "stamp_fully_removed_on_target": False,
        "method_a_ready_to_integrate": False,
        "method_b_language_model_run": False,
        "method_c_layout_model_run": False,
        "method_d_vision_language_model_run": False,
        "stamp_comparison_metrics": [
            dict(row) for row in stamp_rows
        ],
        "no_models_downloaded": True,
        "no_corpus_annotations_or_pipeline_modified": True,
        "outputs": [
            "stamp_red_pixel_screening.csv",
            "stamp_red_screen_contact_sheet.png",
            "language_script_baseline.csv",
            "language_script_baseline.jsonl",
            "stamp_ocr_comparison.jsonl",
            "stamp_ocr_summary.csv",
            "language_stamp_effect.csv",
            "stamp_previews/",
            "candidate_pages.json",
            "lightweight_summary.json",
        ],
    }
    with (OUTPUT_DIR / "lightweight_summary.json").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    with (OUTPUT_DIR / "candidate_pages.json").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        json.dump(CANDIDATE_PAGE_NOTES, stream, ensure_ascii=False, indent=2)
        stream.write("\n")

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Highest red-pixel candidates:")
    for row in red_rows[:8]:
        print(
            row["page_id"],
            "share={:.4f}".format(row["red_pixel_share"]),
            "largest_component={}".format(row["largest_red_component_pixels"]),
            "previous_table_target={}".format(row["previous_table_target"]),
        )
    print("Language/script baseline:")
    for row in language_rows:
        print(
            row["page_id"],
            "tag={}".format(row["source_language_tag"]),
            "prediction={}".format(row["baseline_script_prediction"]),
            "Arabic={}".format(row["arabic_letter_count"]),
            "Latin={}".format(row["latin_letter_count"]),
        )


if __name__ == "__main__":
    main()
