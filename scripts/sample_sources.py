"""Compare deterministic evidence samples locally. Outputs aggregates only."""

import json, sys, re, collections, unicodedata
from pathlib import Path
import pymupdf
from scripts.build_release import policy, require, digest


def words(text):
    return re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())


def check(work):
    docs = json.loads((work / "inventory.json").read_text())
    results = collections.defaultdict(collections.Counter)
    for h, d in sorted(docs.items()):
        if "run" not in d:
            continue
        require(policy(d), "authorization")
        seen = set()
        with (work / (h + ".jsonl")).open() as f:
            for line in f:
                p = json.loads(line)
                src = p["source_text"]
                method = p["selected_candidate"]
                if not src.strip():
                    continue
                tags = []
                if method == "native":
                    tags.append("native")
                if p["language"] == "ar" and method in ("tesseract", "paddle"):
                    tags.append("arabic_ocr")
                if p["tables"]:
                    tags.append("table")
                if p["figures"]:
                    tags.append("figure")
                if p["rotation"]:
                    tags.append("rotated")
                if any("order" in q["code"] for q in p["reviews"]):
                    tags.append("order")
                if re.search(r"\d\s*mg\b", src, re.I):
                    tags.append("mg")
                tags = [t for t in tags if t not in seen and results[t]["sample"] < 8]
                if not tags:
                    continue
                path = Path(d["verified_paths"][0])
                require(digest(path) == h, "source")
                with pymupdf.open(path) as pdf:
                    require(len(pdf) == d["pages"], "page count")
                    text = pdf[p["physical_page"] - 1].get_text()
                bag = collections.Counter(words(text))
                selected = collections.Counter(words(src))
                for t in tags:
                    seen.add(t)
                    r = results[t]
                    r["sample"] += 1
                    if not bag:
                        r["no_text_layer"] += 1
                        continue
                    r["identical_sequence"] += int(words(text) == words(src))
                    r["common_tokens"] += sum((bag & selected).values())
                    r["selected_tokens"] += sum(selected.values())
                    r["different_numbers"] += int(
                        re.findall(r"\d+", src) != re.findall(r"\d+", text)
                    )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    check(Path(sys.argv[1]))
