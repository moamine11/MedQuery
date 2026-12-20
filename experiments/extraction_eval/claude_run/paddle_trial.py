"""Small PaddleOCR-model trial (run through RapidOCR, CPU) on human-verified register strength cells.

Usage: python paddle_trial.py pdf_index.json   (needs pymupdf, opencv, rapidocr)
Run score_validation.py first.
"""
import csv, json, re, sys, time
from pathlib import Path

import cv2
import pymupdf
from rapidocr import RapidOCR

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from build_review import render  # noqa: E402
from register_pipeline import OUT, deskew, find_grid  # noqa: E402
from score_validation import norm  # noqa: E402


def main():
    index = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    pdf = next(v for k, v in index.items() if k.startswith("5863a6ff"))
    rows = [r for r in csv.DictReader((OUT / "validation_register.csv").open(encoding="utf-8")) if r["confirmed"] == "True"]
    engine, pages, result = RapidOCR(), {}, []
    with pymupdf.open(pdf) as document:
        for r in rows:
            number, grid = map(int, re.search(r"-p(\d+)-g(\d+)", r["id"]).groups())
            if number not in pages:
                image = render(document, number, 4)
                gray, _ = deskew(image[:, :, 2].copy())  # red channel, same as the register pipeline
                ys, xs = find_grid(gray)
                pages[number] = (gray, [(a, b) for a, b in zip(ys, ys[1:]) if b - a > 22], xs[-2:])
            gray, bands, (left, right) = pages[number]
            top, bottom = bands[grid]
            cell = cv2.copyMakeBorder(gray[top + 3:bottom - 3, left + 4:right - 4], 16, 16, 16, 16,
                                      cv2.BORDER_CONSTANT, value=255)
            start = time.time()
            out = engine(cv2.cvtColor(cell, cv2.COLOR_GRAY2BGR))
            text = " ".join(out.txts or [])
            result.append({"id": r["id"], "group": r["group"], "human": r["human"], "paddle": text,
                           "match": norm(text) == norm(r["human"]), "tesseract": r["ocr_full"],
                           "tesseract_match": norm(r["ocr_full"]) == norm(r["human"]),
                           "seconds": round(time.time() - start, 2)})
    with (OUT / "paddle_trial.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(result[0]))
        writer.writeheader()
        writer.writerows(result)
    for group in ("A", "B", "C", "all"):
        items = [x for x in result if group in ("all", x["group"])]
        print(group, len(items), "paddle", sum(x["match"] for x in items), "tesseract", sum(x["tesseract_match"] for x in items))
    print("seconds", round(sum(x["seconds"] for x in result), 1))
    for x in result:
        if not x["match"]:
            print(ascii((x["id"], x["human"], x["paddle"])))


if __name__ == "__main__":
    main()
