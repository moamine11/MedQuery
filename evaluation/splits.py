"""Group-level splitting, sealing and leakage checking."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from .schema import all_groups, dumps, split_unit, validate_case


def assign_splits(groups: list[str], dev_frac: float = 0.4, final_frac: float = 0.4,
                  salt: str = "medquery-r1-v1") -> dict[str, str]:
    """Deterministic group -> split by salted hash; stable when groups are added."""
    out = {}
    for g in groups:
        h = int(hashlib.sha256(f"{salt}|{g}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        out[g] = "dev" if h < dev_frac else "final" if h < dev_frac + final_frac else "reserved"
    return out


def assign_balanced(unit_sizes: dict[str, int], fractions=(("dev", 0.4), ("final", 0.4), ("reserved", 0.2)),
                    salt: str = "medquery-r1-v1") -> dict[str, str]:
    """Deterministic, case-count-balanced assignment of whole units (groups) to splits."""
    total = sum(unit_sizes.values())
    load = {name: 0 for name, _ in fractions}
    out = {}
    order = sorted(unit_sizes, key=lambda u: hashlib.sha256(f"{salt}|{u}".encode()).hexdigest())
    for u in sorted(order, key=lambda u: -unit_sizes[u]):  # big units first, hash order breaks ties
        name = max(fractions, key=lambda f: f[1] * total - load[f[0]])[0]
        out[u] = name
        load[name] += unit_sizes[u]
    return out


def load_cases(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def check_group_consistency(cases: list[dict]) -> list[str]:
    seen: dict[str, str] = {}
    bad = []
    for c in cases:
        for g in {split_unit(c), *c.get("extra_group_keys", [])} if c.get("split_unit") is None else {split_unit(c)}:
            if seen.setdefault(g, c["split"]) != c["split"]:
                bad.append(f"split unit {g} spans splits")
    return bad


def seal(cases: list[dict]) -> dict:
    final = sorted((c for c in cases if c["split"] == "final"), key=lambda c: c["case_id"])
    hashes = {c["case_id"]: hashlib.sha256(dumps(c).encode()).hexdigest() for c in final}
    return {"count": len(final), "case_hashes": hashes,
            "manifest_sha256": hashlib.sha256(dumps(hashes).encode()).hexdigest()}


def check_leakage(cases: list[dict], training_groups: set[str], forbidden: set[str] | None = None) -> list[str]:
    bench = {g for c in cases for g in all_groups(c)} | (forbidden or set())
    return sorted(bench & training_groups)


def forbidden_groups(cases: list[dict], task4_groups: set[str] = frozenset()) -> list[str]:
    return sorted({g for c in cases for g in all_groups(c)} | set(task4_groups))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="evaluation.splits")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("validate", "seal"):
        s = sub.add_parser(name); s.add_argument("cases")
    s = sub.add_parser("check-leakage"); s.add_argument("cases"); s.add_argument("--training", required=True)
    a = ap.parse_args(argv)
    cases = load_cases(Path(a.cases))
    if a.cmd == "validate":
        errs = [f"{c.get('case_id')}: {e}" for c in cases for e in validate_case(c)] + check_group_consistency(cases)
        print(f"{len(cases)} cases, {len(errs)} problems"); [print(" ", e) for e in errs]
        return 1 if errs else 0
    if a.cmd == "seal":
        m = seal(cases); print(json.dumps({"count": m["count"], "manifest_sha256": m["manifest_sha256"]})); return 0
    leaked = check_leakage(cases, set(json.loads(Path(a.training).read_text())))
    print(f"leaked groups: {len(leaked)}"); return 1 if leaked else 0


if __name__ == "__main__":
    sys.exit(main())
