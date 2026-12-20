"""Turn the experiment results into reviewable replacement files and a summary.

Writes under ../local/claude_run/. Nothing is applied to the corpus.
"""
import csv, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from register_pipeline import OUT, ROOT, normalize_code  # noqa: E402

FLAGS = OUT.parent / "text_quality_flags.csv"


def main():
    rows = list(csv.DictReader((OUT / "register_rows.csv").open(encoding="utf-8")))
    # Section headings and column titles are not drug rows.
    drugs = [r for r in rows if len(normalize_code(r["code"])) == 6 or r["row_number"].strip(" .|").isdigit()]
    trusted = [r for r in drugs if r["status"] in {"verified", "workbook_match"}]
    with (OUT / "register_clean.jsonl").open("w", encoding="utf-8") as stream:
        for r in drugs:
            ok = r["status"] != "needs_review"
            strength = r["accepted_strength"] if ok else "[strength needs review]"
            name = r["dci"]
            stream.write(json.dumps({
                "physical_page": int(r["physical_page"]), "code": r["code"], "name": name, "workbook_name": r["official_name"], "form": r["form"],
                "strength": r["accepted_strength"] if ok else None, "status": r["status"],
                "text": f"{r['code']} | {name} | {r['form']} | {strength}"}, ensure_ascii=False) + "\n")

    wrong = {(f["asset_sha256"], int(f["physical_page"])) for f in csv.DictReader(FLAGS.open(encoding="utf-8"))
             if f["flag"] == "wrong_language_tag"}
    french = {"le", "la", "les", "des", "et", "pour", "de", "du", "solution", "comprime", "poudre"}
    english = {"the", "and", "of", "for", "with", "to", "in", "is", "are"}
    repairs = [json.loads(l) for l in (OUT / "arabic_repairs.jsonl").open(encoding="utf-8")]
    fixed = {(r["asset_sha256"], r["physical_page"]) for r in repairs if r["accepted"]}
    defective = {(r["asset_sha256"], r["physical_page"]) for r in repairs}
    tags = []
    with (ROOT / "core" / "pages.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            page = json.loads(line)
            key = (page["asset_sha256"], page["physical_page"])
            if key in wrong:
                words = re.findall(r"[a-zà-ÿ]+", (page.get("source_text") or "").lower())
                fr, en = sum(w in french for w in words), sum(w in english for w in words)
                arabic = len(re.findall("[\u0621-\u064a]", page.get("source_text") or ""))
                guess = "ar" if arabic > sum(map(len, words)) else "fr" if fr > en else "en" if en > fr else "check"
                tags.append((*key, page.get("language"), guess))
    with (OUT / "language_tag_fixes.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["asset_sha256", "physical_page", "current_tag", "suggested_tag"])
        writer.writerows(tags)

    passages = Counter()
    with (ROOT / "core" / "chunks.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            chunk = json.loads(line)
            keys = {(chunk["asset_sha256"], p) for p in chunk.get("physical_pages") or []}
            for label, group in (("defective", defective), ("repaired", fixed)):
                if keys & group:
                    passages[label, chunk["decision"]] += 1
    summary = {
        "register_drug_rows": len(drugs), "register_status": dict(Counter(r["status"] for r in drugs)),
        "register_confirmed_by_workbook": len(trusted),
        "arabic_pages": len(repairs), "arabic_replaced": len(fixed),
        "arabic_partial_broken_font": sum(r["accepted"] and r["method"] == "glyph_fold"
                                          and "broken_font_mapping" in r["flags"] for r in repairs),
        "language_tags": dict(Counter(f"{t[2]}->{t[3]}" for t in tags)),
        "passages": {f"{a}_{b}": n for (a, b), n in passages.items()},
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
