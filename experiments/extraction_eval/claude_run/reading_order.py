"""Compare reading order of several extractors against reference anchor sequences.

Usage: python reading_order.py pdf_index.json [--docling]
The Docling run needs the separate environment that has docling installed.
"""
import argparse, json, re, tempfile, time, unicodedata
from itertools import combinations
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE.parent / "local" / "claude_run" / "reading_order"


def squash(text):
    text = unicodedata.normalize("NFKC", text).lower().replace("’", "'")
    return "".join(re.sub(r"-\s*\n\s*", "", text).split()).replace("-", "").replace("*", "").replace("\\", "")


def positions(text, anchors):
    text, found = squash(text), []
    for anchor in anchors:
        word, _, number = anchor.partition("#")
        word, at = squash(word), -1
        for _ in range(int(number or 1)):
            at = text.find(word, at + 1)
            if at < 0:
                break
        found.append(at)
    return found


def order_score(text, anchors):
    where = [p for p in positions(text, anchors) if p >= 0]
    pairs = list(combinations(where, 2))
    return len(where), len(anchors), sum(a < b for a, b in pairs), len(pairs)


def run_docling(pdf, number, converter):
    with tempfile.TemporaryDirectory() as folder:
        single = Path(folder) / "page.pdf"
        with pymupdf.open(pdf) as source, pymupdf.open() as target:
            target.insert_pdf(source, from_page=number - 1, to_page=number - 1)
            target.save(single)
        return converter.convert(single).document.export_to_markdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf_index")
    parser.add_argument("--docling", action="store_true")
    args = parser.parse_args()
    pdfs = json.loads(Path(args.pdf_index).read_text(encoding="utf-8"))
    reference = json.loads((OUT / "reference.json").read_text(encoding="utf-8"))
    wanted = {(r["asset_sha256"], r["physical_page"]) for r in reference}
    corpus = {}
    with (ROOT / "core" / "pages.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            page = json.loads(line)
            if (page["asset_sha256"], page["physical_page"]) in wanted:
                corpus[page["asset_sha256"], page["physical_page"]] = page.get("source_text") or ""
    converter = None
    if args.docling:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        options = PdfPipelineOptions()
        options.do_ocr = False  # these pages have a text layer; only layout and order are tested
        options.do_table_structure = False  # table model not needed for reading order
        converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
    totals, rows = {}, []
    for index, item in enumerate(reference):
        sha, number = item["asset_sha256"], item["physical_page"]
        with pymupdf.open(pdfs[sha]) as document:
            texts = {"corpus": corpus[sha, number], "pymupdf": document[number - 1].get_text(),
                     "pymupdf_sorted": document[number - 1].get_text(sort=True)}
        seconds = 0
        if converter:
            start = time.time()
            texts["docling"] = run_docling(pdfs[sha], number, converter)
            seconds = round(time.time() - start, 1)
        row = {"page": f"{sha[:8]}:{number}", "docling_seconds": seconds}
        for name, text in texts.items():
            (OUT / f"{index}_{name}.txt").write_text(text, encoding="utf-8")
            found, expected, right, pairs = order_score(text, item["anchors_in_reading_order"])
            row[name] = f"{right}/{pairs} pairs, {found}/{expected} anchors"
            total = totals.setdefault(name, [0, 0, 0, 0])
            for i, value in enumerate((right, pairs, found, expected)):
                total[i] += value
        rows.append(row)
        print(index, row, flush=True)
    summary = {name: {"pairs_in_order": f"{t[0]}/{t[1]}", "order_share": round(t[0] / t[1], 3),
                      "anchors_found": f"{t[2]}/{t[3]}"} for name, t in totals.items()}
    (OUT / "scores.json").write_text(json.dumps({"pages": rows, "total": summary}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
