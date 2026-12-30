"""Local stress test of the verifier on real passages (private data; prints aggregates only).

Baseline: an extractive answer (a passage's own sentence) must NOT be rejected.
Perturbations: changing a number, or citing an unrelated passage, must be caught.
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter
from pathlib import Path

from verification import verify_response
from verification.text import numbers, split_sentences

from .review import load_excerpts


def _ev(cid, text, jurisdiction="INT"):
    return {"citation_id": cid, "chunk_id": cid, "asset_sha256": "x", "text": text, "page": 1, "section": None,
            "issuer": "i" + cid, "jurisdiction": jurisdiction, "edition": "e", "eligible": True}


def _bump(sentence: str) -> str | None:
    m = re.search(r"(?<![\w.,])(\d+)(?![\w.,])", sentence)
    if not m or not 1 < int(m.group(1)) < 1000:
        return None
    return sentence[:m.start()] + str(int(m.group(1)) + 3) + sentence[m.end():]


def run(cases: list[dict], excerpts: dict[str, str], seed: int = 7) -> dict:
    rnd = random.Random(seed)
    texts = {cid: t for cid, t in excerpts.items() if len(t) > 200}
    ids = sorted(texts)
    base, base_ok, bump_n, bump_caught, swap_n, swap_caught = Counter(), Counter(), 0, 0, 0, 0
    verdicts = Counter()
    for cid in ids:
        sents = [s for s in split_sentences(texts[cid]) if 40 < len(s) < 300 and re.search(r"[A-Za-z\u0600-\u06FF]{4}", s)]
        if not sents:
            continue
        s = rnd.choice(sents)
        other = rnd.choice([i for i in ids if i != cid])
        r = verify_response({"question": s[:120], "evidence": [_ev("C1", texts[cid])],
                             "response": {"answer": s + " [C1]", "citations": ["C1"], "abstained": False, "language": None}})
        verdicts[r["verdict"]] += 1
        base[1] += 1
        base_ok[1] += r["verdict"] in ("supported", "qualified")
        if numbers(s):
            b = _bump(s)
            if b:
                bump_n += 1
                rb = verify_response({"question": s[:120], "evidence": [_ev("C1", texts[cid])],
                                      "response": {"answer": b + " [C1]", "citations": ["C1"], "abstained": False, "language": None}})
                bump_caught += any(i in ("number_mismatch", "unit_mismatch") for c in rb["claim_checks"] for i in c["issues"])
        swap_n += 1
        rs = verify_response({"question": s[:120], "evidence": [_ev("C1", texts[other])],
                              "response": {"answer": s + " [C1]", "citations": ["C1"], "abstained": False, "language": None}})
        swap_caught += rs["verdict"] != "supported"
    return {"passages": base[1], "baseline_not_rejected": base_ok[1], "baseline_verdicts": dict(verdicts),
            "number_perturbations": bump_n, "number_caught": bump_caught, "unrelated_citation": swap_n, "unrelated_caught": swap_caught}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="evaluation.stress_verifier")
    ap.add_argument("cases", type=Path)
    ap.add_argument("--package", type=Path, required=True)
    a = ap.parse_args(argv)
    cases = [json.loads(l) for l in a.cases.read_text(encoding="utf-8").splitlines() if l.strip()]
    ids = {e["chunk_id"] for c in cases for e in c.get("evidence") or []}
    r = run(cases, load_excerpts(a.package, ids))
    print(json.dumps(r, indent=2))


if __name__ == "__main__":
    main()
