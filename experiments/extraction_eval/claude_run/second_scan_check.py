"""Run the register pipeline on the second scan of the same list and compare row by row.

The French and Arabic nomenclature files carry the same table, scanned separately, so a
disagreement points to a reading error. This is a consistency check, not an independent register.
"""
import csv, json, re, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import register_pipeline as pipeline  # noqa: E402

BASE = pipeline.OUT
SECOND = BASE / "second_scan"
ACCEPTED = {"verified", "workbook_match", "ocr_agreement_only"}


def key(row):
    return row["row_number"].strip(" .|_-[]")


def clean(value):
    return "".join(value.upper().split()).rstrip("*.")


def drug_rows(path):
    rows = csv.DictReader(path.open(encoding="utf-8"))
    return [r for r in rows if key(r).isdigit()]


def main():
    if not (SECOND / "register_rows.csv").is_file():
        pipeline.OUT = SECOND
        sys.argv = [sys.argv[0], sys.argv[1]]
        pipeline.main()
    first = drug_rows(BASE / "register_rows.csv")
    second = {(r["physical_page"], key(r)): r for r in drug_rows(SECOND / "register_rows.csv")}
    out = []
    for row in first:
        other = second.get((row["physical_page"], key(row)))
        a = clean(row["accepted_strength"])
        b = clean(other["accepted_strength"]) if other else ""
        if not other:
            result = "no matching row"
        elif row["status"] in ACCEPTED and other["status"] in ACCEPTED:
            result = "both accept same value" if a == b else "CONFLICT"
        elif row["status"] == "needs_review" and other["status"] in ACCEPTED:
            result = "second scan suggests a value"
        elif row["status"] == "needs_review":
            result = "unresolved in both"
        else:
            result = "only first scan accepts"
        out.append({"physical_page": row["physical_page"], "row_number": key(row), "grid_row": row["grid_row"],
                    "code": row["code"], "first_status": row["status"], "first_value": row["accepted_strength"],
                    "second_status": other["status"] if other else "",
                    "second_value": other["accepted_strength"] if other else "", "result": result})
    with (BASE / "scan_comparison.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(out[0]))
        writer.writeheader()
        writer.writerows(out)
    print("rows", len(out), dict(Counter(r["result"] for r in out)))


if __name__ == "__main__":
    main()
