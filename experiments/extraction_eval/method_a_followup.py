"""Baseline, error, tuning, deskew, and agreement analysis for Method A."""

import argparse
import csv
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import table_experiment as experiment


OUTPUT_DIR = experiment.OUTPUT_DIR / "method_a_followup"
BASELINE_CSV = OUTPUT_DIR / "original_text_baseline.csv"
PATTERN_CSV = OUTPUT_DIR / "gold_strength_pattern_audit.csv"
PATTERN_JSON = OUTPUT_DIR / "gold_strength_pattern_summary.json"
ERRORS_CSV = OUTPUT_DIR / "method_a_strength_errors.csv"
WORST_CSV = OUTPUT_DIR / "method_a_strength_worst_30.csv"
ERRORS_JSON = OUTPUT_DIR / "method_a_strength_error_summary.json"
VARIANTS_CSV = OUTPUT_DIR / "tesseract_variant_scores.csv"
HELDOUT_CSV = OUTPUT_DIR / "heldout_best_setting_scores.csv"
VARIANTS_JSON = OUTPUT_DIR / "tesseract_variant_outputs.json"
DESKEW_JSON = OUTPUT_DIR / "page15_deskew_and_alignment.json"
DESKEW_CELLS_JSON = OUTPUT_DIR / "page15_deskewed_cells.json"
DESKEW_PSM6_JSON = OUTPUT_DIR / "page15_deskewed_psm6_strengths.json"
AGREEMENT_CSV = OUTPUT_DIR / "strength_agreement_by_gold_row.csv"
AGREEMENT_JSON = OUTPUT_DIR / "strength_agreement_summary.json"

LEGACY_STRENGTH_PATTERN = re.compile(
    r"^(?:\d{1,3}(?:[ .]\d{3})+|\d+(?:[.,]\d+)?)"
    r"\s*(?:MG|MCG|G|KG|ML|L|UI|IU|%|MMOL|MEQ|UG|ΜG|µG)"
    r"(?:\s*/\s*(?:\d{1,3}(?:[ .]\d{3})+|\d+(?:[.,]\d+)?)"
    r"\s*(?:MG|MCG|G|KG|ML|L|UI|IU|%|MMOL|MEQ|UG|ΜG|µG)?)?$",
    re.IGNORECASE,
)

VARIANTS = [
    {
        "name": "baseline_limited_psm7_x2_pad4",
        "psm": 7,
        "whitelist_mode": "limited",
        "crop_padding": 4,
        "upscale": 2,
    },
    {
        "name": "no_whitelist_psm7_x2_pad4",
        "psm": 7,
        "whitelist_mode": "none",
        "crop_padding": 4,
        "upscale": 2,
    },
    {
        "name": "wide_whitelist_psm7_x2_pad4",
        "psm": 7,
        "whitelist_mode": "wide",
        "crop_padding": 4,
        "upscale": 2,
    },
    {
        "name": "limited_whitelist_psm6_x2_pad4",
        "psm": 6,
        "whitelist_mode": "limited",
        "crop_padding": 4,
        "upscale": 2,
    },
    {
        "name": "limited_whitelist_psm7_x2_pad12",
        "psm": 7,
        "whitelist_mode": "limited",
        "crop_padding": 12,
        "upscale": 2,
    },
    {
        "name": "limited_whitelist_psm7_x3_pad4",
        "psm": 7,
        "whitelist_mode": "limited",
        "crop_padding": 4,
        "upscale": 3,
    },
]


def load_context():
    manifest = list(experiment.read_jsonl(experiment.MANIFEST_PATH))
    page_records = experiment.load_page_records(manifest)
    original_text = {}
    for row in manifest:
        page = page_records[(row["asset_sha256"], row["physical_page"])]
        original_text[row["page_id"]] = (
            page.get("source_text") or page.get("normalized_text") or ""
        )
    gold_by_page = defaultdict(list)
    for row in experiment.load_gold():
        gold_by_page[row["page_id"]].append(row)
    for rows in gold_by_page.values():
        rows.sort(key=lambda row: row["row_index"])
    return manifest, original_text, gold_by_page


def load_method_a_rows():
    records = json.loads(experiment.CELLS_PATHS["a"].read_text(encoding="utf-8"))
    return {record["page_id"]: record["rows"] for record in records}


def write_csv(path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def original_text_baseline():
    _, original_text, gold_by_page = load_context()
    rows = []
    summary = {"gold_rows": 0, "strength_literal_hits": 0, "dci_literal_hits": 0}
    for page_id, gold_rows in gold_by_page.items():
        for gold in gold_rows:
            text = original_text[page_id]
            strength = experiment.clean_value(gold["strength"])
            dci = experiment.clean_value(gold["dci"])
            strength_hit = strength in text
            dci_hit = dci in text
            summary["gold_rows"] += 1
            summary["strength_literal_hits"] += strength_hit
            summary["dci_literal_hits"] += dci_hit
            rows.append({
                "page_id": page_id,
                "asset_sha256": gold["asset_sha256"],
                "physical_page": gold["physical_page"],
                "row_index": gold["row_index"],
                "row_number": gold["row_number"],
                "gold_dci": gold["dci"],
                "dci_exact_case_sensitive_substring": dci_hit,
                "gold_strength": gold["strength"],
                "strength_exact_case_sensitive_substring": strength_hit,
            })
    write_csv(BASELINE_CSV, rows, list(rows[0]))
    summary["strength_hit_share"] = summary["strength_literal_hits"] / summary["gold_rows"]
    summary["dci_hit_share"] = summary["dci_literal_hits"] / summary["gold_rows"]
    by_page = {}
    for page_id, page_rows in gold_by_page.items():
        page_records = [row for row in rows if row["page_id"] == page_id]
        by_page[page_records[0]["physical_page"]] = {
            "gold_rows": len(page_records),
            "strength_literal_hits": sum(row["strength_exact_case_sensitive_substring"] for row in page_records),
            "dci_literal_hits": sum(row["dci_exact_case_sensitive_substring"] for row in page_records),
        }
    summary["pages"] = by_page
    summary["matching"] = "case-sensitive literal substring; no whitespace or case normalization"
    write_json(OUTPUT_DIR / "original_text_baseline_summary.json", summary)
    print("Original-text exact literal baseline:", json.dumps(summary, ensure_ascii=False))


def gold_strength_pattern_audit():
    _, _, gold_by_page = load_context()
    rows = []
    legacy_failures = []
    expanded_failures = []
    for page_id, gold_rows in gold_by_page.items():
        for gold in gold_rows:
            value = experiment.clean_value(gold["strength"])
            legacy_pass = bool(LEGACY_STRENGTH_PATTERN.fullmatch(value))
            expanded_pass = bool(experiment.STRENGTH_PATTERN.fullmatch(value))
            row = {
                "page_id": page_id,
                "asset_sha256": gold["asset_sha256"],
                "physical_page": gold["physical_page"],
                "row_index": gold["row_index"],
                "row_number": gold["row_number"],
                "gold_strength": gold["strength"],
                "legacy_pattern_pass": legacy_pass,
                "expanded_pattern_pass": expanded_pass,
            }
            rows.append(row)
            if not legacy_pass:
                legacy_failures.append(row)
            if not expanded_pass:
                expanded_failures.append(row)
    write_csv(PATTERN_CSV, rows, list(rows[0]))
    summary = {
        "gold_strengths": len(rows),
        "legacy_pattern_failures": legacy_failures,
        "expanded_pattern_failures": expanded_failures,
        "expanded_pattern": experiment.STRENGTH_PATTERN.pattern,
        "examples": {
            value: bool(experiment.STRENGTH_PATTERN.fullmatch(value))
            for value in (
                "500 000UI/5ML",
                "1/8G. DE POUDRE",
                "100MG**/12,5MG**/ML",
            )
        },
        "no_gold_values_modified": True,
    }
    write_json(PATTERN_JSON, summary)
    print(
        "Gold strength pattern audit:",
        len(legacy_failures), "legacy failures;",
        len(expanded_failures), "expanded-pattern failures.",
    )
    for row in expanded_failures:
        print("EXPANDED_PATTERN_FAIL", row["physical_page"], row["row_number"], repr(row["gold_strength"]))


def edit_distance(left, right):
    previous = list(range(len(right) + 1))
    for left_index, left_char in enumerate(left, 1):
        current = [left_index]
        for right_index, right_char in enumerate(right, 1):
            current.append(min(
                current[-1] + 1,
                previous[right_index] + 1,
                previous[right_index - 1] + (left_char != right_char),
            ))
        previous = current
    return previous[-1]


def build_gold_anchors(gold_rows):
    by_number = defaultdict(list)
    by_code = defaultdict(list)
    by_strength = defaultdict(list)
    for index, row in enumerate(gold_rows):
        by_number[experiment.clean_value(row["row_number"])].append(index)
        by_code[experiment.normalized(row["code"])].append(index)
        by_strength[experiment.normalized(row["strength"])].append(index)
    return by_number, by_code, by_strength


def classify_strength_error(expected_index, expected, actual, gold_rows, anchors):
    raw = actual["cells"]["strength"]["raw"] if actual else ""
    if not raw.strip():
        return "empty", "no OCR strength was produced"
    if "\n" in raw or "\r" in raw:
        return "multi-line cell cut", "raw OCR cell contains a line break"

    by_number, by_code, by_strength = anchors
    number = experiment.clean_value(actual["cells"]["row_number"]["raw"])
    code = experiment.normalized(actual["cells"]["code"]["raw"])
    targets = set()
    if len(by_number.get(number, [])) == 1:
        targets.add(by_number[number][0])
    if len(by_code.get(code, [])) == 1:
        targets.add(by_code[code][0])
    if targets and expected_index not in targets:
        return "wrong row alignment", f"OCR row/code uniquely points to gold row index {min(targets)}"

    strength_targets = by_strength.get(experiment.normalized(raw), [])
    if (
        len(strength_targets) == 1
        and strength_targets[0] != expected_index
        and abs(strength_targets[0] - expected_index) == 1
    ):
        return "wrong row alignment", (
            f"OCR strength exactly matches adjacent gold row index {strength_targets[0]}"
        )
    return "wrong characters", "row identity does not identify a different gold row"


def method_a_strength_errors():
    _, _, gold_by_page = load_context()
    predictions = load_method_a_rows()
    errors = []
    orphan_rows = {}
    for page_id, gold_rows in gold_by_page.items():
        predicted_rows = predictions.get(page_id, [])
        anchors = build_gold_anchors(gold_rows)
        for expected_index, expected in enumerate(gold_rows):
            actual = predicted_rows[expected_index] if expected_index < len(predicted_rows) else None
            expected_strength = experiment.clean_value(expected["strength"])
            raw = actual["cells"]["strength"]["raw"] if actual else ""
            if experiment.normalized(raw) == experiment.normalized(expected_strength):
                continue
            category, basis = classify_strength_error(
                expected_index, expected, actual, gold_rows, anchors
            )
            observed = experiment.clean_value(raw)
            errors.append({
                "page_id": page_id,
                "physical_page": expected["physical_page"],
                "gold_row_index": expected_index,
                "gold_row_number": expected["row_number"],
                "gold_code": expected["code"],
                "gold_dci": expected["dci"],
                "gold_strength": expected["strength"],
                "ocr_row_index": actual["row_index"] if actual else "",
                "ocr_row_number": actual["cells"]["row_number"]["raw"] if actual else "",
                "ocr_code": actual["cells"]["code"]["raw"] if actual else "",
                "ocr_strength_raw": raw,
                "ocr_strength": observed,
                "error_category": category,
                "classification_basis": basis,
                "edit_distance": edit_distance(
                    experiment.normalized(expected_strength),
                    experiment.normalized(observed),
                ),
            })
        orphan_rows[page_id] = max(0, len(predicted_rows) - len(gold_rows))

    priority = {
        "wrong row alignment": 0,
        "empty": 1,
        "multi-line cell cut": 2,
        "wrong characters": 3,
    }
    errors.sort(key=lambda row: (
        priority[row["error_category"]],
        -row["edit_distance"],
        int(row["physical_page"]),
        int(row["gold_row_index"]),
    ))
    fields = list(errors[0]) if errors else [
        "page_id", "physical_page", "gold_row_index", "gold_row_number",
        "gold_code", "gold_dci", "gold_strength", "ocr_row_index",
        "ocr_row_number", "ocr_code", "ocr_strength_raw", "ocr_strength",
        "error_category", "classification_basis", "edit_distance",
    ]
    write_csv(ERRORS_CSV, errors, fields)
    write_csv(WORST_CSV, errors[:30], fields)
    counts = Counter(row["error_category"] for row in errors)
    summary = {
        "gold_strength_cells": sum(len(rows) for rows in gold_by_page.values()),
        "wrong_gold_cells": len(errors),
        "wrong_cell_categories": dict(counts),
        "extra_grid_rows_beyond_gold_count": orphan_rows,
        "worst_pairs_written": min(30, len(errors)),
        "classification_order": [
            "wrong row alignment",
            "empty",
            "multi-line cell cut",
            "wrong characters",
        ],
        "classification_is_heuristic": True,
    }
    write_json(ERRORS_JSON, summary)
    print("Method A wrong gold strength cells:", json.dumps(summary, ensure_ascii=False))


def table_page(physical_page, manifest):
    return next(
        row for row in manifest
        if int(row["physical_page"]) == physical_page and row["page_id"] in experiment.TABLE_PAGE_IDS
    )


def render_table_page(physical_page, manifest):
    row = table_page(physical_page, manifest)
    assets = experiment.load_assets()
    source_root = experiment.source_root_from_environment()
    pdf = experiment.resolve_pdf(row["asset_sha256"], assets, source_root)
    return row, experiment.render_page(pdf, physical_page)


def extract_strength_cells(image, config):
    import cv2

    grid_image = experiment.remove_red_and_upscale(image, scale=2)
    xs, ys = experiment.detect_grid_cells(grid_image)
    if config["upscale"] == 2:
        ocr_image = grid_image
    else:
        ocr_image = experiment.remove_red_and_upscale(image, scale=config["upscale"])
    scale_x = ocr_image.shape[1] / grid_image.shape[1]
    scale_y = ocr_image.shape[0] / grid_image.shape[0]
    strengths = []
    for y0, y1 in zip(ys, ys[1:]):
        x0, x1 = xs[-2], xs[-1]
        crop = experiment.crop_cell(
            ocr_image,
            round(x0 * scale_x),
            round(y0 * scale_y),
            round(x1 * scale_x),
            round(y1 * scale_y),
            padding=config["crop_padding"],
        )
        strengths.append(experiment.tesseract_cell(
            crop,
            "strength",
            psm=config["psm"],
            whitelist_mode=config["whitelist_mode"],
        ))
    return strengths, {"vertical_lines": len(xs), "row_intervals": len(ys) - 1}


def baseline_strengths(rows):
    return [row["cells"]["strength"]["raw"] for row in rows]


def score_strengths(gold_rows, anchor_rows, strength_values):
    aligned = experiment.align_rows_by_identity(gold_rows, anchor_rows)
    exact = matched = covered = pattern_valid = 0
    for gold, actual in zip(gold_rows, aligned):
        if actual is None:
            continue
        matched += 1
        row_index = int(actual["row_index"])
        value = strength_values[row_index] if row_index < len(strength_values) else ""
        if value.strip():
            covered += 1
        if experiment.STRENGTH_PATTERN.fullmatch(experiment.clean_value(value)):
            pattern_valid += 1
        exact += experiment.normalized(value) == experiment.normalized(gold["strength"])
    total = len(gold_rows)
    return {
        "gold_rows": total,
        "matched_rows": matched,
        "nonempty_strengths": covered,
        "exact_strength_matches": exact,
        "exact_strength_match": exact / total if total else None,
        "pattern_valid_strengths": pattern_valid,
        "pattern_valid_share_of_gold_rows": pattern_valid / total if total else None,
    }


def write_tuning_score_reports(payload):
    rows = []
    for result in payload["variants"].values():
        rows.append({
            "physical_page": 4,
            "setting": result["config"]["name"],
            **result["config"],
            **result["score"],
            **result["geometry"],
        })
    heldout_rows = []
    for page_number in (6, 15):
        result = payload["heldout"]["best"][str(page_number)]
        row = {
            "physical_page": page_number,
            "setting": result["setting"],
            **result["config"],
            **result["score"],
            **result["geometry"],
        }
        rows.append(row)
        heldout_rows.append(row)
    write_csv(VARIANTS_CSV, rows, list(rows[0]))
    write_csv(HELDOUT_CSV, heldout_rows, list(heldout_rows[0]))


def run_tesseract_variants():
    manifest, _, gold_by_page = load_context()
    page_id = table_page(4, manifest)["page_id"]
    page_rows = gold_by_page[page_id]
    baseline = load_method_a_rows()
    anchor_rows = baseline[page_id]
    _, image = render_table_page(4, manifest)
    variants = {}
    for index, config in enumerate(VARIANTS):
        if index == 0:
            strengths = baseline_strengths(anchor_rows)
            geometry = {"vertical_lines": 6, "row_intervals": len(strengths)}
        else:
            strengths, geometry = extract_strength_cells(image, config)
        if len(strengths) != len(anchor_rows):
            raise ValueError(
                f"Variant {config['name']} produced {len(strengths)} strength cells; "
                f"baseline row identities have {len(anchor_rows)}."
            )
        score = score_strengths(page_rows, anchor_rows, strengths)
        variants[config["name"]] = {
            "config": config,
            "strengths": strengths,
            "geometry": geometry,
            "score": score,
        }
        print("TUNING", config["name"], score)

    best_index = max(
        range(len(VARIANTS)),
        key=lambda index: (
            variants[VARIANTS[index]["name"]]["score"]["exact_strength_matches"],
            variants[VARIANTS[index]["name"]]["score"]["matched_rows"],
            -index,
        ),
    )
    best_config = VARIANTS[best_index]
    if best_config["name"] == VARIANTS[0]["name"]:
        alternate_index = max(
            range(1, len(VARIANTS)),
            key=lambda index: (
                variants[VARIANTS[index]["name"]]["score"]["exact_strength_matches"],
                variants[VARIANTS[index]["name"]]["score"]["matched_rows"],
                -index,
            ),
        )
        agreement_config = VARIANTS[alternate_index]
    else:
        agreement_config = best_config

    heldout = {"best": {}, "agreement": {}}
    for page_number in (6, 15):
        heldout_row = table_page(page_number, manifest)
        heldout_id = heldout_row["page_id"]
        expected = gold_by_page[heldout_id]
        base_rows = baseline[heldout_id]
        _, heldout_image = render_table_page(page_number, manifest)
        computed = {}
        for label, config in (("best", best_config), ("agreement", agreement_config)):
            name = config["name"]
            if name not in computed:
                if name == VARIANTS[0]["name"]:
                    strengths = baseline_strengths(base_rows)
                    geometry = {"vertical_lines": 6, "row_intervals": len(strengths)}
                else:
                    strengths, geometry = extract_strength_cells(heldout_image, config)
                computed[name] = {
                    "setting": name,
                    "config": config,
                    "strengths": strengths,
                    "geometry": geometry,
                    "score": score_strengths(expected, base_rows, strengths),
                }
            heldout[label][str(page_number)] = computed[name]
        print("HELDOUT", page_number, heldout["best"][str(page_number)]["score"])

    payload = {
        "tuning_page": 4,
        "variants": variants,
        "best_setting": best_config,
        "agreement_setting": agreement_config,
        "heldout": heldout,
        "grid_geometry_fixed_from_baseline_upscale_2": True,
        "method_b_run": False,
    }
    write_json(VARIANTS_JSON, payload)
    write_tuning_score_reports(payload)
    print("Best tuning-page setting:", best_config["name"])
    print("Independent agreement comparator:", agreement_config["name"])


def refresh_tuning_score_reports():
    if not VARIANTS_JSON.is_file():
        raise FileNotFoundError(f"Run the tuning command first: {VARIANTS_JSON}")
    payload = json.loads(VARIANTS_JSON.read_text(encoding="utf-8"))
    write_tuning_score_reports(payload)
    print("Tuning score reports refreshed from saved OCR outputs.")


def estimate_skew(image):
    import cv2
    import numpy as np

    processed = experiment.remove_red_and_upscale(image, scale=2)
    gray = cv2.cvtColor(processed, cv2.COLOR_BGR2GRAY)
    binary = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 12
    )
    height, width = binary.shape
    horizontal_kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT, (max(30, width // 28), 1)
    )
    vertical_kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT, (1, max(30, height // 28))
    )
    horizontal = cv2.morphologyEx(binary, cv2.MORPH_OPEN, horizontal_kernel)
    vertical = cv2.morphologyEx(binary, cv2.MORPH_OPEN, vertical_kernel)

    def angles_for(mask, orientation):
        axis_length = width if orientation == "horizontal" else height
        lines = cv2.HoughLinesP(
            mask,
            1,
            np.pi / 1800,
            threshold=max(60, width // 20),
            minLineLength=int(axis_length * 0.25),
            maxLineGap=int(axis_length * 0.02),
        )
        angles = []
        if lines is None:
            return angles
        for x0, y0, x1, y1 in lines[:, 0]:
            angle = math.degrees(math.atan2(y1 - y0, x1 - x0))
            if orientation == "horizontal" and abs(angle) < 10:
                angles.append(angle)
            elif orientation == "vertical" and abs(abs(angle) - 90) < 10:
                angles.append(angle - 90 if angle > 0 else angle + 90)
        return angles

    horizontal_angles = angles_for(horizontal, "horizontal")
    vertical_angles = angles_for(vertical, "vertical")
    angles = horizontal_angles + vertical_angles
    if not angles:
        raise ValueError("Could not estimate page skew from horizontal or vertical grid lines.")
    return {
        "median_degrees": statistics.median(angles),
        "horizontal_median_degrees": statistics.median(horizontal_angles) if horizontal_angles else None,
        "vertical_median_degrees": statistics.median(vertical_angles) if vertical_angles else None,
        "horizontal_segments": len(horizontal_angles),
        "vertical_segments": len(vertical_angles),
    }


def rotate_to_deskew(image, angle):
    import cv2

    height, width = image.shape[:2]
    center = (width / 2, height / 2)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    cosine = abs(matrix[0, 0])
    sine = abs(matrix[0, 1])
    new_width = int((height * sine) + (width * cosine))
    new_height = int((height * cosine) + (width * sine))
    matrix[0, 2] += (new_width / 2) - center[0]
    matrix[1, 2] += (new_height / 2) - center[1]
    return cv2.warpAffine(
        image,
        matrix,
        (new_width, new_height),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )


def save_grid_overlay(image, path):
    import cv2

    processed = experiment.remove_red_and_upscale(image, scale=2)
    xs, ys = experiment.detect_grid_cells(processed)
    output = image.copy()
    scale_x = output.shape[1] / processed.shape[1]
    scale_y = output.shape[0] / processed.shape[0]
    for x in xs:
        location = round(x * scale_x)
        cv2.line(output, (location, 0), (location, output.shape[0] - 1), (255, 0, 0), 2)
    for y in ys:
        location = round(y * scale_y)
        cv2.line(output, (0, location), (output.shape[1] - 1, location), (0, 255, 0), 2)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), output):
        raise OSError(f"Could not write grid overlay: {path}")
    return {"vertical_lines": len(xs), "horizontal_lines": len(ys), "row_intervals": len(ys) - 1}


def row_alignment_report(gold_rows, predicted_rows):
    by_number, by_code, _ = build_gold_anchors(gold_rows)
    aligned = experiment.align_rows_by_identity(gold_rows, predicted_rows)
    errors = []
    positional_number_matches = positional_code_matches = 0
    for index, expected in enumerate(gold_rows):
        actual = predicted_rows[index] if index < len(predicted_rows) else None
        if actual is None:
            errors.append({
                "gold_row_index": index,
                "gold_row_number": expected["row_number"],
                "ocr_row_index": "",
                "ocr_row_number": "",
                "ocr_code": "",
                "alignment_error": "no positional OCR row",
            })
            continue
        number = experiment.clean_value(actual["cells"]["row_number"]["raw"])
        code = experiment.normalized(actual["cells"]["code"]["raw"])
        number_match = number == experiment.clean_value(expected["row_number"])
        code_match = code == experiment.normalized(expected["code"])
        positional_number_matches += number_match
        positional_code_matches += code_match
        targets = set()
        if len(by_number.get(number, [])) == 1:
            targets.add(by_number[number][0])
        if len(by_code.get(code, [])) == 1:
            targets.add(by_code[code][0])
        if targets and index not in targets:
            errors.append({
                "gold_row_index": index,
                "gold_row_number": expected["row_number"],
                "ocr_row_index": actual["row_index"],
                "ocr_row_number": number,
                "ocr_code": actual["cells"]["code"]["raw"],
                "alignment_error": f"positional row identifies gold index {min(targets)}",
            })
    return {
        "gold_rows": len(gold_rows),
        "ocr_grid_rows": len(predicted_rows),
        "gold_rows_matched_by_number_or_code": sum(actual is not None for actual in aligned),
        "positional_row_number_exact": positional_number_matches,
        "positional_code_exact": positional_code_matches,
        "positional_alignment_errors": errors,
        "extra_ocr_rows": max(0, len(predicted_rows) - len(gold_rows)),
        "missing_ocr_rows": max(0, len(gold_rows) - len(predicted_rows)),
    }


def run_page15_debug():
    import fitz

    manifest, _, gold_by_page = load_context()
    page = table_page(15, manifest)
    _, image = render_table_page(15, manifest)
    before_skew = estimate_skew(image)
    deskewed_image = rotate_to_deskew(image, before_skew["median_degrees"])
    after_skew = estimate_skew(deskewed_image)
    original_overlay = save_grid_overlay(image, OUTPUT_DIR / "page15_grid_overlay.png")
    deskew_overlay = save_grid_overlay(
        deskewed_image, OUTPUT_DIR / "page15_deskewed_grid_overlay.png"
    )
    baseline = load_method_a_rows()[page["page_id"]]
    known_forms = experiment.clean_form_values()
    deskewed_rows = experiment.extract_method_a(
        deskewed_image, page["page_id"], known_forms
    )
    gold_rows = gold_by_page[page["page_id"]]
    psm6_config = next(config for config in VARIANTS if config["psm"] == 6)
    deskewed_psm6_strengths, deskewed_psm6_geometry = extract_strength_cells(
        deskewed_image, psm6_config
    )
    pdf = experiment.resolve_pdf(
        page["asset_sha256"], experiment.load_assets(), experiment.source_root_from_environment()
    )
    with fitz.open(pdf) as document:
        pdf_rotation = document[14].rotation
    report = {
        "physical_page": 15,
        "pdf_rotation_metadata_degrees": pdf_rotation,
        "estimated_grid_skew_before_degrees": before_skew,
        "deskew_rotation_applied_degrees": before_skew["median_degrees"],
        "estimated_grid_skew_after_degrees": after_skew,
        "grid_before": original_overlay,
        "grid_after_deskew": deskew_overlay,
        "baseline_alignment": row_alignment_report(gold_rows, baseline),
        "deskewed_alignment": row_alignment_report(gold_rows, deskewed_rows),
        "baseline_strength_score": score_strengths(
            gold_rows, baseline, baseline_strengths(baseline)
        ),
        "deskewed_strength_score": score_strengths(
            gold_rows, deskewed_rows, baseline_strengths(deskewed_rows)
        ),
        "deskewed_psm6_strength_geometry": deskewed_psm6_geometry,
        "deskewed_psm6_strength_score": score_strengths(
            gold_rows, deskewed_rows, deskewed_psm6_strengths
        ),
    }
    write_json(DESKEW_JSON, report)
    write_json(DESKEW_CELLS_JSON, {
        "page_id": page["page_id"],
        "asset_sha256": page["asset_sha256"],
        "physical_page": 15,
        "engine": "method_a_tesseract_fra_eng_deskewed",
        "rows": deskewed_rows,
    })
    write_json(DESKEW_PSM6_JSON, {
        "page_id": page["page_id"],
        "asset_sha256": page["asset_sha256"],
        "physical_page": 15,
        "config": psm6_config,
        "strengths": deskewed_psm6_strengths,
        "geometry": deskewed_psm6_geometry,
    })
    print("Page 15 deskew analysis:", json.dumps(report, ensure_ascii=False))


def run_strength_agreement():
    if not VARIANTS_JSON.is_file():
        raise FileNotFoundError(f"Run the tuning command first: {VARIANTS_JSON}")
    if not DESKEW_CELLS_JSON.is_file() or not DESKEW_PSM6_JSON.is_file():
        raise FileNotFoundError(f"Run the page-15 deskew command first: {DESKEW_JSON}")
    payload = json.loads(VARIANTS_JSON.read_text(encoding="utf-8"))
    baseline = load_method_a_rows()
    _, _, gold_by_page = load_context()
    agreement_config = payload["agreement_setting"]
    agreement_name = agreement_config["name"]
    manifest = list(experiment.read_jsonl(experiment.MANIFEST_PATH))
    comparison = {}
    for page_number in (4, 6, 15):
        page_id = table_page(page_number, manifest)["page_id"]
        if page_number == 4:
            comparison[str(page_number)] = {
                "anchor_rows": baseline[page_id],
                "baseline_strengths": baseline_strengths(baseline[page_id]),
                "comparison_strengths": payload["variants"][agreement_name]["strengths"],
                "baseline_configuration": VARIANTS[0]["name"],
                "comparison_configuration": agreement_name,
            }
        elif page_number == 6:
            comparison[str(page_number)] = {
                "anchor_rows": baseline[page_id],
                "baseline_strengths": baseline_strengths(baseline[page_id]),
                "comparison_strengths": payload["heldout"]["agreement"][str(page_number)]["strengths"],
                "baseline_configuration": VARIANTS[0]["name"],
                "comparison_configuration": agreement_name,
            }
        else:
            deskew_record = json.loads(DESKEW_CELLS_JSON.read_text(encoding="utf-8"))
            deskew_psm6 = json.loads(DESKEW_PSM6_JSON.read_text(encoding="utf-8"))
            comparison[str(page_number)] = {
                "anchor_rows": deskew_record["rows"],
                "baseline_strengths": baseline_strengths(deskew_record["rows"]),
                "comparison_strengths": deskew_psm6["strengths"],
                "baseline_configuration": "deskewed_limited_whitelist_psm7_x2_pad4",
                "comparison_configuration": "deskewed_" + deskew_psm6["config"]["name"],
            }

    rows = []
    summary_pages = {}
    total_gold = total_accepted = total_exact_accepted = 0
    for page_number in (4, 6, 15):
        page_id = table_page(page_number, manifest)["page_id"]
        expected_rows = gold_by_page[page_id]
        page_comparison = comparison[str(page_number)]
        anchor_rows = page_comparison["anchor_rows"]
        aligned = experiment.align_rows_by_identity(expected_rows, anchor_rows)
        baseline_strengths_for_page = page_comparison["baseline_strengths"]
        variant_strengths = page_comparison["comparison_strengths"]
        accepted_count = exact_count = 0
        for expected, actual in zip(expected_rows, aligned):
            row_index = int(actual["row_index"]) if actual else None
            base_value = (
                baseline_strengths_for_page[row_index]
                if row_index is not None and row_index < len(baseline_strengths_for_page)
                else ""
            )
            variant_value = (
                variant_strengths[row_index]
                if row_index is not None and row_index < len(variant_strengths)
                else ""
            )
            agreed = bool(
                base_value.strip()
                and variant_value.strip()
                and experiment.normalized(base_value) == experiment.normalized(variant_value)
            )
            pattern_pass = bool(
                agreed and experiment.STRENGTH_PATTERN.fullmatch(
                    experiment.clean_value(base_value)
                )
            )
            accepted = agreed and pattern_pass
            exact = accepted and (
                experiment.normalized(base_value) == experiment.normalized(expected["strength"])
            )
            accepted_count += accepted
            exact_count += exact
            rows.append({
                "page_id": page_id,
                "physical_page": page_number,
                "gold_row_index": expected["row_index"],
                "gold_row_number": expected["row_number"],
                "gold_strength": expected["strength"],
                "baseline_ocr_strength": base_value,
                "baseline_setting": page_comparison["baseline_configuration"],
                "comparison_setting": page_comparison["comparison_configuration"],
                "comparison_ocr_strength": variant_value,
                "ocr_configurations_agree": agreed,
                "strength_pattern_pass": pattern_pass,
                "accepted": accepted,
                "accepted_strength_raw": base_value if accepted else "",
                "uncertain": not accepted,
                "accepted_value_exactly_matches_gold": exact,
            })
        count = len(expected_rows)
        total_gold += count
        total_accepted += accepted_count
        total_exact_accepted += exact_count
        summary_pages[str(page_number)] = {
            "gold_strength_cells": count,
            "accepted_cells": accepted_count,
            "coverage": accepted_count / count if count else None,
            "precision_of_accepted": exact_count / accepted_count if accepted_count else None,
            "uncertain_cells": count - accepted_count,
            "uncertain_share": (count - accepted_count) / count if count else None,
        }
    write_csv(AGREEMENT_CSV, rows, list(rows[0]))
    summary = {
        "policy": "accepted only when baseline and comparison OCR agree after whitespace/case normalization and the raw value matches the strength pattern",
        "baseline_configuration_by_page": {
            page: result["baseline_configuration"] for page, result in comparison.items()
        },
        "comparison_configuration_by_page": {
            page: result["comparison_configuration"] for page, result in comparison.items()
        },
        "gold_cells": total_gold,
        "accepted_cells": total_accepted,
        "coverage": total_accepted / total_gold if total_gold else None,
        "precision_of_accepted": (
            total_exact_accepted / total_accepted if total_accepted else None
        ),
        "uncertain_cells": total_gold - total_accepted,
        "uncertain_share": (
            (total_gold - total_accepted) / total_gold if total_gold else None
        ),
        "pages": summary_pages,
        "no_values_auto_corrected": True,
    }
    write_json(AGREEMENT_JSON, summary)
    print("Strength agreement policy summary:", json.dumps(summary, ensure_ascii=False))


def run_baseline_analyses():
    original_text_baseline()
    gold_strength_pattern_audit()
    method_a_strength_errors()


def run_all():
    run_baseline_analyses()
    run_tesseract_variants()
    run_page15_debug()
    run_strength_agreement()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("baseline", help="Compare gold DCI/strengths with original page text.")
    commands.add_parser("errors", help="Classify Method A strength errors and write worst 30 pairs.")
    commands.add_parser("patterns", help="Audit gold strengths against old and expanded grammars.")
    commands.add_parser("tune", help="Tune strength-cell Tesseract settings on page 4 and test held-out pages.")
    commands.add_parser("tune-report", help="Refresh score CSVs from saved tuning outputs without OCR.")
    commands.add_parser("deskew", help="Measure, deskew, and re-evaluate page 15.")
    commands.add_parser("agreement", help="Measure accepted strength coverage and precision.")
    commands.add_parser("all", help="Run all follow-up analyses; does not run Method B.")
    args = parser.parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.command == "baseline":
        original_text_baseline()
    elif args.command == "errors":
        method_a_strength_errors()
    elif args.command == "patterns":
        gold_strength_pattern_audit()
    elif args.command == "tune":
        run_tesseract_variants()
    elif args.command == "tune-report":
        refresh_tuning_score_reports()
    elif args.command == "deskew":
        run_page15_debug()
    elif args.command == "agreement":
        run_strength_agreement()
    elif args.command == "all":
        run_all()


if __name__ == "__main__":
    main()
