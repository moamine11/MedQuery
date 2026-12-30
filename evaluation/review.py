"""Human / clinician review workflow: export sheets, apply decisions as a new version.

Sheets contain passage excerpts and are written ONLY to the private folder.
`apply` never edits the input file; it writes a new versioned JSONL.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .schema import effective_level, final_eligible, needs_independent_review, track_of

COLS = ["priority", "case_id", "split", "track", "language", "risk", "answerability", "question", "history",
        "expected_facts", "evidence_issuer", "evidence_edition", "evidence_page", "evidence_excerpt",
        "decision", "corrections", "reviewer_name", "reviewer_role", "date"]
DECISIONS = {"agree", "disagree", "unsure"}
ROLES = {"human", "clinician"}


def priority(c: dict) -> int:
    """Lower = review first: final-split high-risk, then other final, then high-risk dev, then rest."""
    hi = needs_independent_review(c)
    if track_of(c) == "knowledge_generated":
        return 9
    return (0 if hi else 1) if c["split"] == "final" else (2 if hi else 3)


def load_excerpts(package: Path, chunk_ids: set[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    with (package / "core" / "chunks.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if '"chunk_id"' in line:
                c = json.loads(line)
                if c["chunk_id"] in chunk_ids:
                    out[c["chunk_id"]] = c["retrieval_text"]
    return out


def export(cases: list[dict], excerpts: dict[str, str], out: Path, only_unreviewed: bool = True) -> int:
    rows = []
    for c in cases:
        if only_unreviewed and effective_level(c) in ("human_reviewed", "clinician_verified"):
            continue
        ev = c.get("evidence") or [{}]
        rows.append({
            "priority": priority(c), "case_id": c["case_id"], "split": c["split"], "track": track_of(c),
            "language": c["language"], "risk": c.get("risk"), "answerability": c.get("answerability"),
            "question": c["question"], "history": " | ".join(t["text"] for t in c.get("history") or []),
            "expected_facts": "\n".join(f"- {x}" for x in c.get("expected_facts") or []),
            "evidence_issuer": "; ".join(e.get("issuer", "") for e in ev),
            "evidence_edition": "; ".join(str(e.get("edition")) for e in ev),
            "evidence_page": "; ".join(str(e.get("page")) for e in ev),
            "evidence_excerpt": "\n---\n".join(excerpts.get(e.get("chunk_id"), "(excerpt unavailable)") for e in ev if e),
            "decision": "", "corrections": "", "reviewer_name": "", "reviewer_role": "", "date": ""})
    rows.sort(key=lambda r: (r["priority"], r["case_id"]))
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader(); w.writerows(rows)
    return len(rows)


def apply(cases: list[dict], sheet: Path) -> tuple[list[dict], list[str]]:
    """Return (new cases, problems). 'agree' by a human/clinician raises the level; others only add notes."""
    by_id = {c["case_id"]: json.loads(json.dumps(c)) for c in cases}
    problems = []
    with sheet.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            d = (r.get("decision") or "").strip().lower()
            if not d:
                continue
            cid = r["case_id"]
            if cid not in by_id:
                problems.append(f"{cid}: unknown case"); continue
            role = (r.get("reviewer_role") or "").strip().lower()
            if d not in DECISIONS or role not in ROLES or not r.get("reviewer_name") or not r.get("date"):
                problems.append(f"{cid}: needs decision in {sorted(DECISIONS)}, role in {sorted(ROLES)}, name and date"); continue
            c = by_id[cid]; v = c.setdefault("verification", {})
            note = f" | review {r['date']} by {r['reviewer_name']} ({role}): {d}" + (f"; {r['corrections']}" if r.get("corrections") else "")
            v["notes"] = (v.get("notes", "") + note).strip()
            if d == "agree":
                v.update(status="clinician_verified" if role == "clinician" else "human_reviewed",
                         reviewer_kind=role, reviewer=r["reviewer_name"], date=r["date"])
                c["independent_review"] = True
            else:
                c["review_flag"] = d  # disagree/unsure: case needs rework, stays at its previous level
    return list(by_id.values()), problems


def main(argv=None):
    ap = argparse.ArgumentParser(prog="evaluation.review")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export"); e.add_argument("cases", type=Path); e.add_argument("--package", type=Path, required=True)
    e.add_argument("--out", type=Path, default=Path("data/benchmark/private/review_sheet.csv"))
    a = sub.add_parser("apply"); a.add_argument("cases", type=Path); a.add_argument("sheet", type=Path); a.add_argument("--out", type=Path, required=True)
    s = sub.add_parser("status"); s.add_argument("cases", type=Path)
    n = ap.parse_args(argv)
    cases = [json.loads(l) for l in n.cases.read_text(encoding="utf-8").splitlines() if l.strip()]
    if n.cmd == "export":
        ids = {e["chunk_id"] for c in cases for e in c.get("evidence") or []}
        print(f"wrote {export(cases, load_excerpts(n.package, ids), n.out)} rows to {n.out}")
    elif n.cmd == "apply":
        if n.out.resolve() == n.cases.resolve():
            raise SystemExit("refusing to overwrite the input; choose a new --out version")
        new, probs = apply(cases, n.sheet)
        n.out.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in new), encoding="utf-8")
        print(f"wrote {len(new)} cases; {len(probs)} problems"); [print(" ", p) for p in probs]
    else:
        from collections import Counter
        print("effective level:", dict(Counter(effective_level(c) for c in cases)))
        print("final-eligible:", sum(final_eligible(c) for c in cases), "of", sum(c["split"] == "final" for c in cases), "final-split")


if __name__ == "__main__":
    main()
