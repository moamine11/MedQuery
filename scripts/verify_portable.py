"""Cross-check final portable rankings against the database with offline query vectors."""

from collections import Counter
import sys, json
from pathlib import Path
import heapq, math
from scripts.build_release import require, policy, sha, SPEC
from scripts.research import PROBES, LocalE5Encoder


def check(root):
    stats = json.loads((root / "statistics.json").read_text())
    vectors, _ = LocalE5Encoder(
        SPEC, local_files_only=True, device="cpu"
    ).encode_queries([p[0] for p in PROBES.values()])
    queries = dict(zip(PROBES, vectors))
    hits = {k: [] for k in PROBES}
    states = Counter()
    seen = set()
    aliases = set()
    for layer in ["core", "temporary"]:
        assets = {}
        with (root / layer / "assets.jsonl").open() as f:
            for a in map(json.loads, f):
                require(policy(a) and a["eligible"], "policy")
                assets[a["sha"]] = a
        with (root / layer / "chunks.jsonl").open() as f:
            for c in map(json.loads, f):
                require(
                    c["asset_sha256"] in assets
                    and sha(c["retrieval_text"].encode()) == c["text_hash"],
                    "identity",
                )
                states[c["decision"]] += 1
                if c["decision"] == "alias":
                    aliases.add(c["text_hash"])
                if c["decision"] != "research":
                    continue
                lang = c["language_tag"]
                q = queries[lang]
                v = c["vector"]
                require(
                    c["text_hash"] not in seen and not c["reasons"] and c["spans"],
                    "visibility",
                )
                seen.add(c["text_hash"])
                similarity = sum(a * b for a, b in zip(q, v)) / (
                    math.hypot(*q) * math.hypot(*v)
                )
                hits[lang].append(
                    (similarity, PROBES[lang][1] in c["retrieval_text"].casefold())
                )
    require(aliases <= seen and states == stats["outcome"], "alias or totals")
    for lang, results in hits.items():
        best = heapq.nlargest(5, results)
        print(lang, len(results), round(best[0][0], 4), sum(x[1] for x in best))


if __name__ == "__main__":
    check(Path(sys.argv[1]))
