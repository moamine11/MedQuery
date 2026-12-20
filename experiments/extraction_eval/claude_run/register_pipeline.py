"""Row-preserving extraction of the scanned drug register, checked against the drug workbook.

Reads the source PDF and core/observations.jsonl, writes under ../local/claude_run/.
The corpus is never modified.
"""
import argparse, csv, json, os, re, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import pymupdf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE.parent / "local" / "claude_run"
TESSDATA = OUT / "tessdata"
TESSERACT = os.environ.get("TESSERACT", r"C:\Program Files\Tesseract-OCR\tesseract.exe")
COLUMNS = ["row_number", "code", "dci", "form", "strength"]


def normalize(value):
    value = "".join(value.upper().split()).replace("|", "")
    return value.strip(".,;:_-[]'\"").replace("µ", "U").replace("Μ", "U")


def normalize_code(value):
    """'13 6 047' -> '13G047'. The letter position is often read as a digit."""
    text = re.sub(r"[^0-9A-Z]", "", value.upper())
    if len(text) != 6:
        return text
    letter = {"6": "G", "8": "B", "0": "D", "5": "S", "4": "A"}.get(text[2], text[2])
    return text[:2] + letter + text[3:]


# A letter that Tesseract confuses with a digit, sitting where a number belongs.
SUSPICIOUS = re.compile(r"(^|/)[SOIL]+(MG|ML|G|UI|%)|\d[SO]+(MG|ML|G|UI)|[SO]\d|\d\s*PG")  # PG: microgram sign misread as picogram


def load_workbook():
    """code -> {'names': set, 'strengths': {normalized: original}} from the official workbooks."""
    codes = {}
    with (ROOT / "core" / "observations.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            code = normalize_code(row.get("dci_code") or "")
            cell = (row.get("field_cells") or {}).get("strength_original")
            value = (row.get("cells") or {}).get(cell, {}).get("value") if cell else None
            if not code or value in (None, ""):
                continue
            entry = codes.setdefault(code, {"names": set(), "strengths": {}})
            entry["names"].add(row.get("dci_name") or "")
            entry["strengths"][normalize(str(value))] = str(value).strip()
    return codes


def deskew(gray):
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 1800, 200, minLineLength=gray.shape[1] // 4, maxLineGap=10)
    angles = []
    for x0, y0, x1, y1 in (lines.reshape(-1, 4) if lines is not None else []):
        angle = np.degrees(np.arctan2(y1 - y0, x1 - x0))
        if abs(angle) < 5:
            angles.append(angle)
    angle = float(np.median(angles)) if angles else 0.0
    matrix = cv2.getRotationMatrix2D((gray.shape[1] / 2, gray.shape[0] / 2), angle, 1)
    return cv2.warpAffine(gray, matrix, gray.shape[::-1], flags=cv2.INTER_CUBIC, borderValue=255), angle


def line_positions(mask, axis, share):
    profile = (mask > 0).sum(axis=axis)
    hits = np.where(profile > share * mask.shape[axis])[0]
    groups = []
    for position in hits:
        if groups and position - groups[-1][-1] <= 4:
            groups[-1].append(position)
        else:
            groups.append([position])
    return [int(np.mean(group)) for group in groups]


def find_grid(gray):
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 12)
    h, w = gray.shape
    horizontal = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((1, w // 25), np.uint8))
    vertical = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((h // 60, 1), np.uint8))
    return line_positions(horizontal, 1, 0.35), line_positions(vertical, 0, 0.30)


def read_cells(images, language, psm):
    """OCR many cell images with one Tesseract process."""
    with tempfile.TemporaryDirectory() as folder:
        names = []
        for number, image in enumerate(images):
            name = os.path.join(folder, f"{number:05d}.png")
            cv2.imwrite(name, image)
            names.append(name)
        listing = os.path.join(folder, "list.txt")
        Path(listing).write_text("\n".join(names), encoding="utf-8")
        result = subprocess.run(
            [TESSERACT, listing, "stdout", "--tessdata-dir", str(TESSDATA), "-l", language, "--psm", str(psm)],
            capture_output=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}, check=True)
        texts = result.stdout.decode("utf-8", "replace").split("\f")
    return [texts[i].strip() if i < len(texts) else "" for i in range(len(images))]


def extract_page(args):
    pdf_path, number = args
    with pymupdf.open(pdf_path) as document:
        pixmap = document[number - 1].get_pixmap(matrix=pymupdf.Matrix(4, 4))
    rgb = np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)[:, :, :3]
    # The red channel makes the red stamp almost white while black print stays black.
    gray, angle = deskew(rgb[:, :, 0].copy())
    ys, xs = find_grid(gray)
    if len(xs) < 6 or len(ys) < 3:
        return number, angle, [], f"grid not found (columns={len(xs) - 1}, rows={len(ys) - 1})"
    xs = xs[-6:]
    bands = [(top, bottom) for top, bottom in zip(ys, ys[1:]) if bottom - top > 22]
    cells = []
    for top, bottom in bands:
        for left, right in zip(xs, xs[1:]):
            crop = gray[top + 5:bottom - 4, left + 6:right - 5]
            cells.append(cv2.copyMakeBorder(crop, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255))
    first = read_cells(cells, "fra", 6)
    strength_cells = cells[4::5]
    softened = [cv2.resize(c, None, fx=0.7, fy=0.7, interpolation=cv2.INTER_AREA) for c in strength_cells]
    second = read_cells(softened, "eng", 6)
    rows = []
    for index in range(len(bands)):
        row = dict(zip(COLUMNS, (" ".join(t.split()) for t in first[index * 5:index * 5 + 5])))
        row["strength"] = "".join(first[index * 5 + 4].splitlines())
        row["strength_second"] = "".join(second[index].splitlines())
        if row["code"] or row["strength"]:
            rows.append({"physical_page": number, "grid_row": index, **row})
    return number, angle, rows, ""


def verify(row, workbook):
    entry = workbook.get(normalize_code(row["code"]))
    first, second = normalize(row["strength"]), normalize(row["strength_second"])
    agree = bool(first) and first == second
    official = entry["strengths"] if entry else {}
    confirmed = next((v for v in (first, second) if v.rstrip("*") in official or v in official), "")
    if confirmed:
        status, value = ("verified" if agree else "workbook_match"), confirmed
    elif agree and re.search(r"\d", first) and not SUSPICIOUS.search(first):
        status, value = "ocr_agreement_only", first
    else:
        status, value = "needs_review", ""
    row.update(status=status, accepted_strength=value,
               official_name=sorted(entry["names"])[0] if entry else "",
               official_strengths="; ".join(sorted(official.values())[:4]))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    workbook = load_workbook()
    with pymupdf.open(args.pdf) as document:
        count = document.page_count
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(extract_page, [(args.pdf, n) for n in range(1, count + 1)]))
    rows = [verify(row, workbook) for _, _, page_rows, _ in results for row in page_rows]
    with (OUT / "register_rows.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    log = [{"page": n, "angle": round(a, 3), "rows": len(r), "problem": p} for n, a, r, p in results]
    (OUT / "register_pages.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    print("workbook codes", len(workbook))
    for item in log:
        print(item)


if __name__ == "__main__":
    main()
