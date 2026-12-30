"""Select candidate passages for benchmark drafting from the private R1 package.

Runs locally. Reads core/ only (never temporary/), keeps public-authority issuers
and research-eligible passages, and writes candidates to the git-ignored private
folder. Prints counts only.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from .schema import group_key

PUBLIC_ISSUER = re.compile(
    r"\bWHO\b|World Health|Alg[eé]rie|Alg[eé]rienne|Journal Officiel|\bHAS\b|Haute Autorit|Maroc|Liban",
    re.I)


EXTENDED_ISSUER = re.compile(r"\bSIGN\b|KDIGO|Kidney Disease|\bESH\b|ESCMID|\bEASL\b|\bAAN\b|USPSTF|Preventive Services", re.I)
PROFILES = {"public": PUBLIC_ISSUER, "extended": EXTENDED_ISSUER}  # extended = society guidelines approved 2026-12-21


def iter_jsonl(path: Path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def select(package: Path, min_tokens=80, max_tokens=420, profile: str = "public"):
    assets = {}
    for a in iter_jsonl(package / "core" / "assets.jsonl"):
        if a.get("temporary") or not a.get("eligible"):
            continue
        pub = a.get("publisher") or ""
        if not PROFILES[profile].search(pub):
            continue
        m = a.get("meta") or {}
        assets[a["sha"]] = {
            "issuer": pub, "title": a.get("title") or "", "language": m.get("language"),
            "edition": a.get("edition_label"), "published_on": a.get("published_on"),
            "specialty": a.get("specialty"), "source_url": m.get("acquisition_url"),
            "pages": a.get("pages"),
        }
    out = []
    for c in iter_jsonl(package / "core" / "chunks.jsonl"):
        a = assets.get(c["asset_sha256"])
        if not a or c.get("decision") != "research":
            continue
        if not (min_tokens <= c.get("token_count", 0) <= max_tokens):
            continue
        out.append({
            "asset_sha256": c["asset_sha256"], "chunk_id": c["chunk_id"],
            "page": (c.get("physical_pages") or [None])[0], "section": c.get("section_label") or c.get("heading"),
            "language": c.get("language_tag"), "text": c["retrieval_text"],
            "group_key": group_key(a["issuer"], a["title"]), **{k: a[k] for k in
            ("issuer", "title", "edition", "published_on", "specialty", "source_url")},
        })
    return assets, out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="evaluation.select_sources")
    ap.add_argument("--package", required=True, type=Path)
    ap.add_argument("--profile", choices=sorted(PROFILES), default="public")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    a.out = a.out or Path(f"data/benchmark/private/candidates{'' if a.profile == 'public' else '_' + a.profile}.jsonl")
    assets, cands = select(a.package, profile=a.profile)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", encoding="utf-8") as f:
        for c in cands:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"assets={len(assets)} candidates={len(cands)} groups={len({c['group_key'] for c in cands})}")
    print("by language:", dict(Counter(c["language"] for c in cands)))
    print("by issuer:", dict(Counter(c["issuer"][:30] for c in cands).most_common(8)))


if __name__ == "__main__":
    main()
