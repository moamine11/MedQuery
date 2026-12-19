"""Isolated table-OCR experiment. All generated files stay under local/.

On an HPC node, make the corpus, local annotations/sample, this script, and source
PDFs available at their expected relative paths, then run:
    python table_experiment.py prepare
    python table_experiment.py run --method b --confirm-ocr
PaddlePaddle wheels are platform/CUDA-specific; install the matching PaddlePaddle
build and PaddleOCR 2.x on the HPC before running Method B.

For Method A, install Tesseract with French and English data, then run:
    python table_experiment.py run --method a --confirm-ocr
If local/tessdata exists, the runner uses those language files automatically.
"""

import argparse
import csv
import hashlib
import html
import json
import os
import random
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path

EXPERIMENT_DIR = Path(__file__).resolve().parent
CORPUS_ROOT = EXPERIMENT_DIR.parents[1]
LOCAL_ROOT = EXPERIMENT_DIR / "local"
OUTPUT_DIR = LOCAL_ROOT / "table_experiment"
ANNOTATIONS_PATH = LOCAL_ROOT / "annotations.jsonl"
SAMPLE_PATH = LOCAL_ROOT / "sample_pages.jsonl"
PAGES_PATH = CORPUS_ROOT / "core" / "pages.jsonl"
ASSETS_PATH = CORPUS_ROOT / "core" / "assets.jsonl"
MANIFEST_PATH = OUTPUT_DIR / "experiment_pages.jsonl"
GOLD_PATH = OUTPUT_DIR / "gold_template.csv"
REVIEW_PATH = OUTPUT_DIR / "page_review.csv"
CELLS_PATHS = {
    "a": OUTPUT_DIR / "table_cells_method_a.json",
    "b": OUTPUT_DIR / "table_cells_method_b.json",
}
EXTRACTION_PATHS = {
    "a": LOCAL_ROOT / "improved_extractions_method_a.jsonl",
    "b": LOCAL_ROOT / "improved_extractions_method_b.jsonl",
}
CANONICAL_EXTRACTIONS_PATH = LOCAL_ROOT / "improved_extractions.jsonl"
REPORT_PATH = OUTPUT_DIR / "before_after_report.csv"
METRICS_PATH = OUTPUT_DIR / "gold_metrics.json"
HTML_PATH = OUTPUT_DIR / "side_by_side.html"
IMAGE_DIR = OUTPUT_DIR / "page_images"

TABLE_PAGE_IDS = {
    "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:4",
    "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:6",
    "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:7",
    "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:15",
}
GOLD_PAGE_IDS = {
    "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:4",
    "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:6",
    "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b:15",
}
TABLE_COLUMNS = ("row_number", "code", "dci", "form", "strength")
CODE_PATTERN = re.compile(r"^\d{1,2}\s+[A-Z]\s+\d{3}$", re.IGNORECASE)
STRENGTH_NUMBER = r"(?:\d{1,3}(?:[ .]\d{3})+|\d+(?:[.,]\d+)?)(?:\s*/\s*\d+(?:[.,]\d+)?)?"
STRENGTH_UNIT = (
    r"(?:MG|MCG|UG|ΜG|µG|μG|G|KG|ML|L|UI|IU|MMOL|MEQ|%|"
    r"STICK|PUL|HEURE|GELULE|FLC?|FL\.?C?)"
)
STRENGTH_TERM = rf"{STRENGTH_NUMBER}\s*{STRENGTH_UNIT}\*{{0,2}}"
STRENGTH_EXPRESSION = (
    rf"{STRENGTH_TERM}(?:\s*/\s*(?:{STRENGTH_TERM}|{STRENGTH_UNIT}\*{{0,2}}))*"
)
STRENGTH_ALTERNATIVE = (
    rf"(?:\s*\(\s*(?:OU\s+)?{STRENGTH_EXPRESSION}"
    rf"(?:\s*(?:OU|-)\s*{STRENGTH_EXPRESSION})*\s*\))?"
)
STRENGTH_DESCRIPTION = (
    r"(?:\s+DE\s+(?:POUDRE|LYOPHILISAT|CONC\.?|SOLUTION\s+RECONSTITUEE))?"
)
STRENGTH_PATTERN = re.compile(
    rf"^{STRENGTH_EXPRESSION}{STRENGTH_ALTERNATIVE}(?:\s*\.)?"
    rf"{STRENGTH_DESCRIPTION}(?:\s*\.)?(?:\s*\*{{0,2}})?\s*\.?$",
    re.IGNORECASE,
)
TESSERACT_WHITELISTS = {
    "row_number": "0123456789",
    "code": "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ ",
    "dci": "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸÆŒàâäçéèêëîïôöùûüÿæœ-' ",
    "form": "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸÆŒàâäçéèêëîïôöùûüÿæœ-'./ ",
    "strength": "0123456789., /%ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzµμ",
}
TESSERACT_WIDE_WHITELIST = (
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    "ÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸÆŒàâäçéèêëîïôöùûüÿæœ"
    ".,/%*()'- µμ"
)


def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def prepare():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    annotations = list(read_jsonl(ANNOTATIONS_PATH))
    samples = {row["page_id"]: row for row in read_jsonl(SAMPLE_PATH)}
    by_id = {}
    for annotation in annotations:
        page_id = annotation["page_id"]
        if page_id not in samples:
            raise ValueError(f"Annotation is outside the saved sample: {page_id}")
        sample = samples[page_id]
        quality = annotation.get("text_quality")
        categories = annotation.get("error_categories") or []
        has_observed_error = bool(categories or annotation.get("explanation", "").strip())
        if quality == "bad" or (quality == "acceptable" and has_observed_error):
            by_id[page_id] = (annotation, sample, "error_page")

    missing_targets = TABLE_PAGE_IDS - set(by_id)
    if missing_targets:
        raise ValueError(f"Expected annotated table page(s) missing from error set: {sorted(missing_targets)}")

    good_by_language = defaultdict(list)
    for annotation in annotations:
        if annotation.get("text_quality") == "good":
            page_id = annotation["page_id"]
            sample = samples[page_id]
            good_by_language[sample.get("language", "unknown")].append((annotation, sample))

    rng = random.Random(20261218)
    for candidates in good_by_language.values():
        rng.shuffle(candidates)
    controls = []
    languages = sorted(good_by_language)
    while len(controls) < 10 and any(good_by_language.values()):
        for language in languages:
            if good_by_language[language] and len(controls) < 10:
                annotation, sample = good_by_language[language].pop()
                if sample["page_id"] not in by_id:
                    controls.append((annotation, sample, "control"))
    if len(controls) != 10:
        raise ValueError(f"Expected 10 good regression controls; found {len(controls)}.")

    rows = []
    ordered_ids = sorted(TABLE_PAGE_IDS, key=lambda page_id: int(page_id.rsplit(":", 1)[1]))
    ordered_ids += sorted(set(by_id) - TABLE_PAGE_IDS)
    for page_id in ordered_ids:
        annotation, sample, _ = by_id[page_id]
        rows.append(make_manifest_row(annotation, sample, "table_target" if page_id in TABLE_PAGE_IDS else "error_page"))
    for annotation, sample, role in controls:
        rows.append(make_manifest_row(annotation, sample, role))
    write_jsonl(MANIFEST_PATH, rows)

    if not GOLD_PATH.exists():
        with GOLD_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=[
                "page_id", "asset_sha256", "physical_page", "row_index",
                "row_number", "code", "dci", "form", "strength",
            ])
            writer.writeheader()
            for page_id in sorted(GOLD_PAGE_IDS, key=lambda value: int(value.rsplit(":", 1)[1])):
                row = next(item for item in rows if item["page_id"] == page_id)
                writer.writerow({
                    "page_id": page_id,
                    "asset_sha256": row["asset_sha256"],
                    "physical_page": row["physical_page"],
                    "row_index": "",
                    "row_number": "",
                    "code": "",
                    "dci": "",
                    "form": "",
                    "strength": "",
                })

    if not REVIEW_PATH.exists():
        with REVIEW_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=[
                "page_id", "role", "original_quality", "method_a_verdict",
                "method_b_verdict", "review_notes",
            ])
            writer.writeheader()
            for row in rows:
                writer.writerow({
                    "page_id": row["page_id"],
                    "role": row["role"],
                    "original_quality": row["original_quality"],
                    "method_a_verdict": "unchanged" if row["role"] == "control" else "",
                    "method_b_verdict": "unchanged" if row["role"] == "control" else "",
                    "review_notes": "",
                })

    counts = Counter(row["role"] for row in rows)
    print(f"Wrote {len(rows)} selected page IDs to {MANIFEST_PATH}")
    print("Selection:", dict(counts))
    print(f"Gold template: {GOLD_PATH} (three pages; add one CSV row per real table row)")
    print(f"Page review sheet: {REVIEW_PATH}")


def make_manifest_row(annotation, sample, role):
    return {
        "page_id": sample["page_id"],
        "asset_sha256": sample["asset_sha256"],
        "physical_page": int(sample["physical_page"]),
        "language": sample.get("language"),
        "selected_candidate": sample.get("selected_candidate"),
        "role": role,
        "original_quality": annotation.get("text_quality"),
        "original_error_categories": annotation.get("error_categories") or [],
        "original_explanation": annotation.get("explanation", ""),
    }


def load_page_records(manifest):
    wanted = {(row["asset_sha256"], row["physical_page"]) for row in manifest}
    found = {}
    for page in read_jsonl(PAGES_PATH):
        key = (page.get("asset_sha256"), int(page.get("physical_page") or 0))
        if key in wanted:
            found[key] = page
            if len(found) == len(wanted):
                break
    missing = wanted - set(found)
    if missing:
        raise KeyError(f"Missing {len(missing)} selected page record(s) in core/pages.jsonl.")
    return found


def load_assets():
    assets = {}
    for asset in read_jsonl(ASSETS_PATH):
        digest = asset.get("sha") or asset.get("asset_sha256")
        if digest:
            assets[digest] = asset
    return assets


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_pdf(asset_sha256, assets, source_root):
    asset = assets.get(asset_sha256)
    if asset is None:
        raise KeyError(f"No asset metadata for {asset_sha256}")
    hints = list(asset.get("verified_paths") or []) + list(asset.get("paths") or [])
    for hint in dict.fromkeys(hints):
        hinted = Path(hint)
        candidate = hinted if hinted.is_absolute() else source_root / hinted
        if candidate.is_file() and sha256_file(candidate) == asset_sha256:
            return candidate

    names = {Path(hint).name.casefold() for hint in hints if Path(hint).name}
    candidates = sorted(path for path in source_root.rglob("*.pdf") if path.name.casefold() in names)
    for candidate in candidates:
        if sha256_file(candidate) == asset_sha256:
            return candidate

    for candidate in sorted(source_root.rglob("*.pdf")):
        if candidate in candidates:
            continue
        if sha256_file(candidate) == asset_sha256:
            return candidate
    raise FileNotFoundError(f"No source PDF matched SHA-256 {asset_sha256} under {source_root}")


def source_root_from_environment():
    value = os.environ.get("MEDQUERY_SOURCE_ROOT", "").strip()
    root = Path(value).expanduser() if value else EXPERIMENT_DIR.parents[2] / "data"
    if not root.is_dir():
        raise FileNotFoundError(f"Source PDF folder does not exist: {root}")
    return root


def render_page(pdf_path, physical_page, scale=2.0):
    try:
        import fitz
    except ImportError as error:
        raise RuntimeError("Install PyMuPDF in this Python environment: python -m pip install PyMuPDF") from error
    with fitz.open(pdf_path) as document:
        page_number = int(physical_page)
        if not 1 <= page_number <= len(document):
            raise IndexError(f"Page {page_number} is outside {pdf_path} ({len(document)} pages)")
        pixmap = document[page_number - 1].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        import numpy as np
        import cv2
        image = cv2.imdecode(np.frombuffer(pixmap.tobytes("png"), dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"Could not decode rendered page {page_number} from {pdf_path}")
        return image


def remove_red_and_upscale(image, scale=2):
    import cv2
    import numpy as np
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    red = cv2.bitwise_or(
        cv2.inRange(hsv, np.array([0, 55, 45]), np.array([12, 255, 255])),
        cv2.inRange(hsv, np.array([168, 55, 45]), np.array([180, 255, 255])),
    )
    cleaned = image.copy()
    cleaned[red > 0] = (255, 255, 255)
    return cv2.resize(cleaned, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


def line_runs(mask, axis, threshold_ratio=0.25):
    import numpy as np
    projection = np.count_nonzero(mask, axis=axis)
    threshold = max(8, int(projection.max() * threshold_ratio)) if projection.size else 8
    active = projection >= threshold
    starts = np.flatnonzero(active & ~np.r_[False, active[:-1]])
    ends = np.flatnonzero(active & ~np.r_[active[1:], False])
    return [int((start + end) // 2) for start, end in zip(starts, ends)]


def merge_nearby_lines(lines, max_gap):
    clusters = []
    for line in sorted(lines):
        if clusters and line - clusters[-1][-1] <= max_gap:
            clusters[-1].append(line)
        else:
            clusters.append([line])
    return [int(round(sum(cluster) / len(cluster))) for cluster in clusters]


def detect_grid_cells(image):
    import cv2
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    binary = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 12
    )
    height, width = binary.shape
    horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, width // 28), 1))
    vertical_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(30, height // 28)))
    horizontal = cv2.morphologyEx(binary, cv2.MORPH_OPEN, horizontal_kernel)
    vertical = cv2.morphologyEx(binary, cv2.MORPH_OPEN, vertical_kernel)
    xs = merge_nearby_lines(
        [x for x in line_runs(vertical, axis=0) if width * 0.02 <= x <= width * 0.98],
        max_gap=18,
    )
    ys = merge_nearby_lines(
        [y for y in line_runs(horizontal, axis=1) if 0 < y < height - 1],
        max_gap=10,
    )
    if len(xs) != len(TABLE_COLUMNS) + 1 or len(ys) < 3:
        raise ValueError(
            f"Could not confirm a ruled five-column table: expected {len(TABLE_COLUMNS) + 1} "
            f"vertical lines and at least 3 horizontal lines, detected {len(xs)} and {len(ys)}. "
            "No fallback OCR was attempted."
        )
    return xs, ys


def crop_cell(image, x0, y0, x1, y1, padding=4):
    height, width = image.shape[:2]
    left = max(0, x0 + padding)
    top = max(0, y0 + padding)
    right = min(width, x1 - padding)
    bottom = min(height, y1 - padding)
    if right <= left or bottom <= top:
        return image[0:0, 0:0]
    return image[top:bottom, left:right]


def find_tesseract():
    configured = os.environ.get("TESSERACT_CMD", "tesseract")
    executable = shutil.which(configured)
    if executable:
        return executable
    configured_path = Path(configured)
    if configured_path.is_file():
        return str(configured_path)
    default_path = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if configured == "tesseract" and default_path.is_file():
        return str(default_path)
    return None


def tesseract_cell(image, column, language="fra+eng", psm=7, whitelist_mode="limited"):
    import cv2
    executable = find_tesseract()
    if not executable:
        raise RuntimeError(
            "Tesseract is not installed/on PATH. Install Tesseract with fra and eng data, "
            "or set TESSERACT_CMD to its executable. OCR was not started."
        )
    if image.size == 0:
        return ""
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("Could not encode a table cell for Tesseract.")
    command = [executable, "stdin", "stdout", "-l", language, "--psm", str(psm)]
    if whitelist_mode == "limited":
        whitelist = TESSERACT_WHITELISTS[column]
    elif whitelist_mode == "wide":
        whitelist = TESSERACT_WIDE_WHITELIST
    elif whitelist_mode == "none":
        whitelist = None
    else:
        raise ValueError(f"Unknown Tesseract whitelist mode: {whitelist_mode}")
    if whitelist:
        command.extend(["-c", f"tessedit_char_whitelist={whitelist}"])
    environment = os.environ.copy()
    local_tessdata = OUTPUT_DIR / "tessdata"
    if not environment.get("TESSDATA_PREFIX") and local_tessdata.is_dir():
        environment["TESSDATA_PREFIX"] = str(local_tessdata)
    result = subprocess.run(
        command, input=encoded.tobytes(), capture_output=True, check=False, env=environment
    )
    if result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Tesseract failed for column {column}: {message}")
    return result.stdout.decode("utf-8", errors="replace").strip()


def clean_value(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def clean_form_values():
    forms = set()
    if GOLD_PATH.exists():
        with GOLD_PATH.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                value = clean_value(row.get("form")).casefold()
                if value and all(clean_value(row.get(column)) for column in TABLE_COLUMNS):
                    forms.add(value)
    return forms


def validate_rows(page_id, raw_rows, known_forms):
    validated = []
    previous_number = None
    for raw in raw_rows:
        raw_values = {column: str(raw.get(column) or "") for column in TABLE_COLUMNS}
        values = {column: clean_value(raw_values[column]) for column in TABLE_COLUMNS}
        header_text = " ".join(values.values()).casefold()
        if not validated and (
            "code" in header_text or "dci" in header_text or "n°" in header_text
        ):
            continue
        row_index = len(validated)
        checks = {}
        row_number = values["row_number"]
        try:
            number_value = int(row_number)
        except ValueError:
            number_value = None
        if number_value is None:
            sequential = False
        elif previous_number is None:
            sequential = True
        else:
            sequential = number_value == previous_number + 1
        if number_value is not None:
            previous_number = number_value
        checks["row_number"] = (sequential, "row number must increase by 1")
        code = values["code"]
        checks["code"] = (
            bool(CODE_PATTERN.fullmatch(code)),
            "code must match the number-letter-three-digit pattern",
        )
        checks["dci"] = (bool(values["dci"]), "empty DCI cell")
        form_value = values["form"].casefold()
        checks["form"] = (
            bool(known_forms) and form_value in known_forms,
            "form is not in manually verified gold forms",
        )
        strength = values["strength"]
        checks["strength"] = (
            bool(STRENGTH_PATTERN.fullmatch(strength)),
            "strength does not match the amount/unit pattern",
        )
        cells = {}
        for column in TABLE_COLUMNS:
            passed, rule = checks[column]
            cells[column] = {
                "raw": raw_values[column],
                "normalized": values[column],
                "uncertain": not passed,
                "rule": None if passed else rule,
            }
        validated.append({
            "page_id": page_id,
            "row_index": row_index,
            "cells": cells,
            "uncertain": any(cell["uncertain"] for cell in cells.values()),
            "text": " | ".join(raw_values[column] for column in TABLE_COLUMNS),
        })
    return validated


def extract_method_a(
    image,
    page_id,
    known_forms,
    *,
    psm=7,
    whitelist_mode="limited",
    crop_padding=4,
    upscale=2,
):
    cleaned = remove_red_and_upscale(image, scale=upscale)
    xs, ys = detect_grid_cells(cleaned)
    raw_rows = []
    for y0, y1 in zip(ys, ys[1:]):
        cells = []
        for x0, x1 in zip(xs, xs[1:]):
            cells.append(crop_cell(cleaned, x0, y0, x1, y1, padding=crop_padding))
        raw_rows.append({
            column: tesseract_cell(cell, column, psm=psm, whitelist_mode=whitelist_mode)
            for column, cell in zip(TABLE_COLUMNS, cells)
        })
    return validate_rows(page_id, raw_rows, known_forms)


class TableHtmlParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self._in_row = False
        self._in_cell = False
        self._cell_parts = []
        self._row = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "tr":
            self._in_row = True
            self._row = []
        elif tag.lower() in {"td", "th"} and self._in_row:
            self._in_cell = True
            self._cell_parts = []

    def handle_data(self, data):
        if self._in_cell:
            self._cell_parts.append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in {"td", "th"} and self._in_cell:
            self._row.append(" ".join(self._cell_parts).strip())
            self._cell_parts = []
            self._in_cell = False
        elif tag == "tr" and self._in_row:
            if self._row:
                self.rows.append(self._row)
            self._row = []
            self._in_row = False


def extract_method_b(image, page_id, known_forms, engine):
    result = engine(image)
    raw_rows = []
    for item in result:
        if item.get("type") != "table":
            continue
        table_result = item.get("res") or {}
        table_html = table_result.get("html") or ""
        parser = TableHtmlParser()
        parser.feed(table_html)
        for cells in parser.rows:
            if len(cells) != len(TABLE_COLUMNS):
                cells = (cells + [""] * len(TABLE_COLUMNS))[:len(TABLE_COLUMNS)]
            raw_rows.append(dict(zip(TABLE_COLUMNS, cells)))
    if not raw_rows:
        return [{
            "page_id": page_id,
            "row_index": 0,
            "cells": {
                column: {"raw": "", "uncertain": True, "rule": "table model returned no five-column rows"}
                for column in TABLE_COLUMNS
            },
            "uncertain": True,
            "text": " | ".join([""] * len(TABLE_COLUMNS)),
        }]
    return validate_rows(page_id, raw_rows, known_forms)


def run_method(method, activate=False):
    if method not in {"a", "b"}:
        raise ValueError("Method must be 'a' or 'b'.")
    manifest = list(read_jsonl(MANIFEST_PATH))
    if not manifest:
        raise ValueError(f"Run --prepare first; no manifest at {MANIFEST_PATH}")
    page_records = load_page_records(manifest)
    assets = load_assets()
    source_root = source_root_from_environment()
    known_forms = clean_form_values()
    table_ids = TABLE_PAGE_IDS
    backend = None
    if method == "b":
        try:
            from paddleocr import PPStructure
        except ImportError as error:
            raise RuntimeError(
                "Method B requires PaddleOCR PP-Structure. Install the matching PaddlePaddle "
                "and PaddleOCR packages on the HPC before running this method."
            ) from error
        backend = PPStructure(table=True, ocr=True, show_log=False, lang="en")

    structured = []
    extraction_rows = []
    pdf_cache = {}
    for row in manifest:
        key = (row["asset_sha256"], row["physical_page"])
        page = page_records[key]
        if row["page_id"] not in table_ids:
            text = page.get("source_text") or page.get("normalized_text") or ""
            extraction_rows.append({
                "page_id": row["page_id"],
                "asset_sha256": row["asset_sha256"],
                "physical_page": row["physical_page"],
                "text": text,
                "engine": f"method_{method}_passthrough",
            })
            continue
        if row["asset_sha256"] not in pdf_cache:
            pdf_cache[row["asset_sha256"]] = resolve_pdf(row["asset_sha256"], assets, source_root)
        image = render_page(pdf_cache[row["asset_sha256"]], row["physical_page"])
        if method == "a":
            page_rows = extract_method_a(image, row["page_id"], known_forms)
        else:
            page_rows = extract_method_b(image, row["page_id"], known_forms, backend)
        structured.append({
            "page_id": row["page_id"],
            "asset_sha256": row["asset_sha256"],
            "physical_page": row["physical_page"],
            "engine": "method_a_tesseract_fra_eng" if method == "a" else "method_b_paddle_ppstructure",
            "rows": page_rows,
        })
        extraction_rows.append({
            "page_id": row["page_id"],
            "asset_sha256": row["asset_sha256"],
            "physical_page": row["physical_page"],
            "text": "\n".join(result["text"] for result in page_rows),
            "engine": "method_a_tesseract_fra_eng" if method == "a" else "method_b_paddle_ppstructure",
        })

    cells_path = CELLS_PATHS[method]
    with cells_path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(structured, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    write_jsonl(EXTRACTION_PATHS[method], extraction_rows)
    if activate:
        shutil.copyfile(EXTRACTION_PATHS[method], CANONICAL_EXTRACTIONS_PATH)
    print(f"Structured cells: {cells_path}")
    print(f"Page text: {EXTRACTION_PATHS[method]}")
    if activate:
        print(f"Activated for the audit notebook: {CANONICAL_EXTRACTIONS_PATH}")


def normalized(value):
    return clean_value(value).casefold()


def load_gold():
    with GOLD_PATH.open(encoding="utf-8-sig", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if row.get("row_index", "").strip()]
    for row in rows:
        row["row_index"] = int(row["row_index"])
        missing = [column for column in TABLE_COLUMNS if not clean_value(row.get(column))]
        if missing:
            raise ValueError(
                f"Gold row {row['page_id']}:{row['row_index']} is missing: {', '.join(missing)}"
            )
    return rows


def load_method_rows(method):
    path = CELLS_PATHS[method]
    if not path.is_file():
        return {}
    records = json.loads(path.read_text(encoding="utf-8"))
    return {
        record["page_id"]: record["rows"]
        for record in records
    }


def align_rows_by_identity(expected_rows, predicted_rows):
    by_number = defaultdict(list)
    by_code = defaultdict(list)
    for row in predicted_rows:
        row_number = clean_value(row["cells"]["row_number"]["raw"])
        if row_number.isdigit():
            by_number[row_number].append(row)
        code = normalized(row["cells"]["code"]["raw"])
        if code:
            by_code[code].append(row)

    used = set()
    aligned = []
    for expected in expected_rows:
        number = clean_value(expected.get("row_number", ""))
        code = normalized(expected.get("code", ""))
        actual = None
        for candidates in (by_number.get(number, []), by_code.get(code, [])):
            actual = next((row for row in candidates if id(row) not in used), None)
            if actual:
                used.add(id(actual))
                break
        aligned.append(actual)
    return aligned


def compute_gold_metrics():
    gold = load_gold()
    if not gold:
        raise ValueError(
            f"Fill in {GOLD_PATH}: duplicate a page's placeholder row for each real drug row, "
            "enter row_index starting at 0, and type the verified values by hand."
        )
    metrics = {}
    gold_by_page = defaultdict(list)
    for row in gold:
        gold_by_page[row["page_id"]].append(row)
    for method in ("a", "b"):
        if not CELLS_PATHS[method].is_file() or not EXTRACTION_PATHS[method].is_file():
            metrics[method] = {"status": "not_run"}
            continue
        predictions = load_method_rows(method)
        per_column = Counter()
        per_column_correct = Counter()
        page_metrics = {}
        strength_valid = strength_total = dose_exact = 0
        for page_id, expected_rows in gold_by_page.items():
            expected_rows.sort(key=lambda row: row["row_index"])
            predicted_rows = predictions.get(page_id, [])
            aligned = align_rows_by_identity(expected_rows, predicted_rows)
            page_correct = page_total = 0
            for expected, actual in zip(expected_rows, aligned):
                for column in TABLE_COLUMNS:
                    value = clean_value(expected.get(column, ""))
                    if not value:
                        continue
                    per_column[column] += 1
                    page_total += 1
                    if actual and normalized(actual["cells"][column]["raw"]) == normalized(value):
                        per_column_correct[column] += 1
                        page_correct += 1
                strength = clean_value(actual["cells"]["strength"]["raw"]) if actual else ""
                gold_strength = clean_value(expected.get("strength", ""))
                dose_exact += bool(actual and normalized(strength) == normalized(gold_strength))
            for actual in predicted_rows:
                strength = clean_value(actual["cells"]["strength"]["raw"])
                strength_total += 1
                strength_valid += bool(STRENGTH_PATTERN.fullmatch(strength))
            page_metrics[page_id] = {
                "gold_rows": len(expected_rows),
                "rows_found": sum(
                    clean_value(row["cells"]["row_number"]["raw"]).isdigit()
                    for row in predicted_rows
                ),
                "grid_rows_extracted": len(predicted_rows),
                "gold_rows_matched": sum(actual is not None for actual in aligned),
                "cell_accuracy": page_correct / page_total if page_total else None,
            }
        metrics[method] = {
            "status": "available",
            "row_alignment": "exact row number, then exact code",
            "pages": page_metrics,
            "cell_accuracy_by_column": {
                column: per_column_correct[column] / per_column[column]
                if per_column[column] else None
                for column in TABLE_COLUMNS
            },
            "strength_pattern_share": strength_valid / strength_total if strength_total else None,
            "exact_dose_match_to_gold": dose_exact / len(gold) if gold else None,
        }
    with METRICS_PATH.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(metrics, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Metrics written to {METRICS_PATH}")


def original_text_by_page(manifest):
    page_records = load_page_records(manifest)
    return {
        row["page_id"]: (
            page_records[(row["asset_sha256"], row["physical_page"])].get("source_text")
            or page_records[(row["asset_sha256"], row["physical_page"])].get("normalized_text")
            or ""
        )
        for row in manifest
    }


def create_page_report():
    manifest = list(read_jsonl(MANIFEST_PATH))
    original = original_text_by_page(manifest)
    method_text = {}
    for method in ("a", "b"):
        path = EXTRACTION_PATHS[method]
        method_text[method] = {
            row["page_id"]: row["text"]
            for row in read_jsonl(path)
        } if path.exists() else {}
    reviews = {}
    if REVIEW_PATH.exists():
        with REVIEW_PATH.open(encoding="utf-8-sig", newline="") as stream:
            reviews = {row["page_id"]: row for row in csv.DictReader(stream)}
    with REPORT_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "page_id", "role", "original_quality", "method_a_status",
            "method_b_status", "method_a_text_unchanged", "method_b_text_unchanged",
        ])
        writer.writeheader()
        for row in manifest:
            review = reviews.get(row["page_id"], {})
            is_table_target = row["page_id"] in TABLE_PAGE_IDS
            for method in ("a", "b"):
                verdict = review.get(f"method_{method}_verdict", "").strip()
                if verdict and verdict not in {"improved", "unchanged", "regressed"}:
                    raise ValueError(
                        f"Invalid {method.upper()} verdict {verdict!r} for {row['page_id']}; "
                        "use improved, unchanged, or regressed."
                    )
            statuses = {}
            for method in ("a", "b"):
                if not EXTRACTION_PATHS[method].is_file():
                    statuses[method] = "not_run"
                elif not is_table_target:
                    statuses[method] = "unchanged"
                else:
                    statuses[method] = (
                        review.get(f"method_{method}_verdict", "").strip() or "pending_review"
                    )
            writer.writerow({
                "page_id": row["page_id"],
                "role": row["role"],
                "original_quality": row["original_quality"],
                "method_a_status": statuses["a"],
                "method_b_status": statuses["b"],
                "method_a_text_unchanged": method_text["a"].get(row["page_id"]) == original[row["page_id"]] if row["page_id"] in method_text["a"] else "",
                "method_b_text_unchanged": method_text["b"].get(row["page_id"]) == original[row["page_id"]] if row["page_id"] in method_text["b"] else "",
            })
    print(f"Per-page report written to {REPORT_PATH}; fill verdicts in {REVIEW_PATH} after reviewing the side-by-side page.")


def write_side_by_side():
    manifest = list(read_jsonl(MANIFEST_PATH))
    page_records = load_page_records(manifest)
    assets = load_assets()
    source_root = source_root_from_environment()
    originals = {
        row["page_id"]: page_records[(row["asset_sha256"], row["physical_page"])].get("source_text")
        or page_records[(row["asset_sha256"], row["physical_page"])].get("normalized_text")
        or ""
        for row in manifest
    }
    extractions = {}
    for method in ("a", "b"):
        path = EXTRACTION_PATHS[method]
        extractions[method] = {
            row["page_id"]: row["text"] for row in read_jsonl(path)
        } if path.exists() else {}
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    pdf_cache = {}
    cards = []
    for row in manifest:
        if row["asset_sha256"] not in pdf_cache:
            try:
                pdf_cache[row["asset_sha256"]] = resolve_pdf(row["asset_sha256"], assets, source_root)
            except FileNotFoundError:
                pdf_cache[row["asset_sha256"]] = None
        if pdf_cache[row["asset_sha256"]] is None:
            image_markup = "<div class='missing-image'>Original PDF unavailable in the local data folder.</div>"
        else:
            image_path = IMAGE_DIR / f"{row['page_id'].replace(':', '_')}.png"
            image = render_page(pdf_cache[row["asset_sha256"]], row["physical_page"], scale=1.1)
            import cv2
            if not cv2.imwrite(str(image_path), image):
                raise OSError(f"Could not write preview image: {image_path}")
            image_src = html.escape((Path("page_images") / image_path.name).as_posix())
            image_markup = f"<img src='{image_src}'>"
        cards.append(
            f"<section><h2>{html.escape(row['page_id'])}</h2>"
            f"<p>{html.escape(row['role'])} | original rating: "
            f"{html.escape(str(row['original_quality']))}</p>"
            f"<div class='columns'><figure>{image_markup}"
            f"<figcaption>Original PDF page</figcaption></figure>"
            f"<pre><b>Original extraction</b>\n{html.escape(originals[row['page_id']])}</pre>"
            f"<pre><b>Method A</b>\n"
            f"{html.escape(extractions['a'].get(row['page_id'], 'Not run'))}</pre>"
            f"<pre><b>Method B</b>\n"
            f"{html.escape(extractions['b'].get(row['page_id'], 'Not run'))}</pre></div></section>"
        )
    content = """<!doctype html><meta charset="utf-8"><title>Table OCR comparison</title>
<style>body{font:14px Arial;margin:1.5rem}section{border-bottom:1px solid #bbb;padding:1rem 0}
.columns{display:grid;grid-template-columns:repeat(4,minmax(18rem,1fr));gap:1rem;align-items:start}
figure{margin:0}img{max-width:100%;height:auto}.missing-image{padding:1rem;background:#fff2cc}
pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:70vh;overflow:auto;background:#f5f5f5;padding:.75rem}</style>
""" + "\n".join(cards)
    HTML_PATH.write_text(content, encoding="utf-8")
    print(f"Side-by-side view written to {HTML_PATH}")


def activate(method):
    source = EXTRACTION_PATHS[method]
    if not source.is_file():
        raise FileNotFoundError(f"Run method {method.upper()} first: {source}")
    shutil.copyfile(source, CANONICAL_EXTRACTIONS_PATH)
    print(f"Activated method {method.upper()} for the audit notebook: {CANONICAL_EXTRACTIONS_PATH}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="Select annotated pages and write local templates only.")
    run_parser = commands.add_parser("run", help="Run OCR for four target table pages; requires explicit user approval.")
    run_parser.add_argument("--method", choices=("a", "b"), required=True)
    run_parser.add_argument(
        "--confirm-ocr",
        action="store_true",
        help="Required acknowledgement before starting OCR/model inference.",
    )
    run_parser.add_argument("--activate", action="store_true", help="Copy this method to the notebook's improved_extractions.jsonl.")
    commands.add_parser("evaluate", help="Compute metrics against manually entered gold rows.")
    commands.add_parser("report", help="Generate side-by-side view and per-page status report.")
    activate_parser = commands.add_parser("activate", help="Select a previously run method for the audit notebook.")
    activate_parser.add_argument("--method", choices=("a", "b"), required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare()
    elif args.command == "run":
        if not args.confirm_ocr:
            parser.error("OCR can be compute-intensive; rerun with --confirm-ocr only after approving the run.")
        run_method(args.method, args.activate)
    elif args.command == "evaluate":
        compute_gold_metrics()
    elif args.command == "report":
        write_side_by_side()
        create_page_report()
    elif args.command == "activate":
        activate(args.method)


if __name__ == "__main__":
    main()
