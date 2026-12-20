"""Score register_rows.csv against hand-typed reference strengths."""
import csv, json
from collections import Counter
from pathlib import Path

from register_pipeline import OUT, normalize, normalize_code

gold = []
with (OUT.parent / "table_experiment" / "gold_template.csv").open(encoding="utf-8-sig") as stream:
    for row in csv.DictReader(stream):
        gold.append((int(row["physical_page"]), row["row_number"], row["code"], row["strength"]))
with (OUT / "gold_page7_ai.csv").open(encoding="utf-8") as stream:
    for row in csv.DictReader(stream):
        gold.append((7, row["row_number"], row["code"], row["strength"]))
rows = list(csv.DictReader((OUT / "register_rows.csv").open(encoding="utf-8")))
summary, errors = {}, []
for page in (4, 6, 7, 15):
    predicted = [r for r in rows if int(r["physical_page"]) == page]
    by_number = {r["row_number"].strip(" .|"): r for r in predicted}
    by_code = {normalize_code(r["code"]): r for r in predicted if len(normalize_code(r["code"])) == 6}
    totals = Counter()
    for _, number, code, strength in (g for g in gold if g[0] == page):
        totals["reference"] += 1
        row = by_number.get(number) or by_code.get(normalize_code(code))
        if row is None:
            errors.append((page, number, strength, "row missing"))
            continue
        totals["rows_found"] += 1
        expected = normalize(strength)
        totals["ocr_exact"] += normalize(row["strength"]) == expected
        status = row["status"]
        totals[status] += 1
        if status != "needs_review":
            correct = row["accepted_strength"].rstrip("*") == expected.rstrip("*")
            totals[status + "_correct"] += correct
            if not correct:
                errors.append((page, number, strength, f"{status}: {row['accepted_strength']}"))
    summary[page] = dict(totals)
(OUT / "register_scores.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
for page, totals in summary.items():
    print(page, totals)
print("overall status", dict(Counter(r["status"] for r in rows)), "rows", len(rows))
print("wrong accepted / missing:", errors[:25], len(errors))
