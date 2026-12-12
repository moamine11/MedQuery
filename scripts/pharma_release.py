"""Export original workbook observations with conservative, reversible search fields."""

from scripts.build_release import baseline, dump, require
from ingestion.pharma.normalization import key, strength_key, strength_parts
from collections import Counter, defaultdict
import sys, json
from pathlib import Path


def fields(row):
    raw = (row["strength_original"] or "").strip()
    value, unit = strength_parts(raw)
    keys = {k: key(row[k]) for k in ("dci_name", "brand_name", "form")}
    keys["strength"] = strength_key(raw)
    flags = ["missing_" + k for k, v in keys.items() if not v]
    if raw and value is None:
        flags.append("unparsed_strength")
    for name, col in zip(keys, ("dci_key", "brand_key", "form_key", "strength_key")):
        if keys[name] != row[col]:
            flags.append("key_difference_" + col)
    if row["issues"]:
        flags.append("import_issues")
    if not row["concept_id"]:
        flags.append("unlinked")
    return dict(
        search=keys,
        flags=flags,
        parsed_value=str(value) if value is not None else None,
        parsed_unit=unit,
        verified=False,
    )


def prepare(work):
    docs, _, _ = baseline(work / "baseline.jsonl")
    hashes = {v["id"]: k for k, v in docs.items()}
    sheets = {}
    books = {}
    counts = Counter()
    dups = Counter()
    variants = defaultdict(set)
    statuses = Counter()
    with (work / "observations.jsonl").open("w") as out, (work / "sheets.jsonl").open(
        "w"
    ) as meta, (work / "baseline.jsonl").open() as f:
        for line in f:
            if not line.startswith("{"):
                continue
            row = json.loads(line)
            if row["kind"] == "workbook":
                require(
                    not row["synthetic"] and row["review_state"] == "pending", "batch"
                )
                books[row["id"]] = row
            if row["kind"] == "sheet":
                require(row["completed"], "incomplete")
                b = books[row["batch_id"]]
                sheets[row["id"]] = hashes[b["asset_id"]]
                print(dump(dict(row, book=b, sha=sheets[row["id"]])), file=meta)
            if row["kind"] != "observation":
                continue
            require(row["review_state"] == "unresolved", "unexpected review")
            extra = fields(row)
            k = tuple(extra["search"].values())
            if all(k):
                dups[k] += 1
            if k[-1]:
                variants[k[-1]].add(row["strength_original"])
            counts.update(extra["flags"])
            counts["rows"] += 1
            statuses[row["registration_status"]] += 1
            extra["sha"] = sheets[row["section_id"]]
            # Preserve the exact numeric literals of source cells.
            print(line.rstrip()[:-1] + "," + dump(extra)[1:], file=out)
    require(
        (len(books), len(sheets), counts["rows"]) == (22, 74, 141367), "pharma coverage"
    )
    stats = dict(
        counts,
        states=statuses,
        repeated_keys=sum(n - 1 for n in dups.values()),
        variant_strength_keys=sum(len(v) > 1 for v in variants.values()),
    )
    (work / "pharma.json").write_text(dump(stats))
    print(stats)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
