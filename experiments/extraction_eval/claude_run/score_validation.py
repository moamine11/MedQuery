"""Score the human review CSVs against the extraction. Reads and writes only under ../local/.

Usage: python score_validation.py register_review.csv arabic_review.csv
"""
import csv, json, re, sys, unicodedata
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "local" / "claude_run"


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def norm(value):
    """Compare strengths ignoring spacing, case, micro-sign variants, decimal comma and footnote stars."""
    text = unicodedata.normalize("NFKC", value or "").upper().replace("Μ", "U").replace(",", ".")
    text = re.sub(r"(\d+\.\d*?)0+(?!\d)", r"\1", text)
    return re.sub(r"[\s*]", "", re.sub(r"(\d)\.(?!\d)", r"\1", text))


def numbers(value):
    return re.findall(r"\d+(?:\.\d+)?", norm(value))


def main(register_csv, arabic_csv):
    human = read(register_csv)
    fixes = Path(register_csv).with_name("corrections.csv")  # confirmed fixes; the exported CSV stays untouched
    for fix in read(fixes) if fixes.is_file() else []:
        next(h for h in human if h["id"] == fix["id"])[fix["field"]] = fix["value"]
    rows = {(r["physical_page"], r["grid_row"]): r for r in read(OUT / "register_rows.csv")}
    scans = {(r["physical_page"], r["grid_row"]): r for r in read(OUT / "scan_comparison.csv")}
    detail, shown = [], Counter()
    for h in human:
        group, page, grid = re.fullmatch(r"(\w)-p(\d+)-g(\d+)", h["id"]).groups()
        shown[group] += 1
        if h["verdict"] != "typed and checked" and not h["strength"].strip():
            continue
        r, s = rows[page, grid], scans.get((page, grid), {})
        first, second = r["strength"], r["strength_second"]
        item = {"id": h["id"], "group": group, "confirmed": h["verdict"] == "typed and checked",
                "human": h["strength"], "pipeline_status": r["status"], "accepted": r["accepted_strength"],
                "ocr_full": first, "ocr_second_pass": second, "scan1": s.get("first_value", ""),
                "scan2": s.get("second_value", ""), "scan_result": s.get("result", "")}
        for key in ("accepted", "ocr_full", "ocr_second_pass", "scan1", "scan2"):
            item[key + "_match"] = "" if not item[key] else (
                "exact" if norm(item[key]) == norm(h["strength"])
                else "same numbers" if numbers(item[key]) == numbers(h["strength"]) else "DIFFERENT")
        item["edited"] = ";".join(k for k, src in (("row_number", "row_number"), ("code", "code"),
                                                    ("name", "dci"), ("form", "form"))
                                  if h[k].strip() != r[src].strip(" .|" if k == "row_number" else None).strip())
        detail.append(item)
    with (OUT / "validation_register.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(detail[0]))
        writer.writeheader()
        writer.writerows(detail)
    print("shown", dict(shown))
    print("confirmed", dict(Counter(d["group"] for d in detail if d["confirmed"])),
          "typed but not confirmed", [d["id"] for d in detail if not d["confirmed"]])
    for group in "ABC":
        items = [d for d in detail if d["group"] == group and d["confirmed"]]
        for key in ("accepted", "scan1", "scan2"):
            print(group, key, dict(Counter(d[key + "_match"] or "empty" for d in items)), "of", len(items))
    print("edited fields", dict(Counter(e for d in detail for e in d["edited"].split(";") if e)))
    for d in detail:
        if "DIFFERENT" in (d["accepted_match"], d["scan1_match"], d["scan2_match"]):
            print("DIFF", d["id"], "human=", d["human"], "| accepted=", d["accepted"], "| scan1=", d["scan1"],
                  "| scan2=", d["scan2"], "|", d["pipeline_status"])

    pages = read(arabic_csv)
    repairs = [json.loads(l) for l in (OUT / "arabic_repairs.jsonl").open(encoding="utf-8")]
    method = {(r["asset_sha256"][:8], str(r["physical_page"])): (tuple(r["flags"]), r["method"]) for r in repairs}
    by_class = defaultdict(Counter)
    for p in pages:
        sha, number = re.search(r"-(\w{8})-p(\d+)", p["id"]).groups()
        flags, how = method[sha, number]
        by_class[f"{'+'.join(flags)} / {how}"][p["verdict"]] += 1
    print("arabic", dict(Counter(p["verdict"] for p in pages)))
    for name, counts in by_class.items():
        print("  ", name, dict(counts))
    print("ticked", {k: [p["id"] for p in pages if p[k] == "true"] for k in
                     ("drug_names", "doses", "units", "page_number", "order", "missing")})


if __name__ == "__main__":
    main(*sys.argv[1:3])
