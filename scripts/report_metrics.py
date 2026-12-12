"""Select public aggregates from private validation results. Never export passages or asset IDs."""

import sys, json
from pathlib import Path


def metrics(w):
    def read(name):
        return json.loads((w / name).read_text())

    data = read("package/statistics.json")
    selected = {
        k: data[k]
        for k in (
            "outcome",
            "reasons",
            "research_languages",
            "language",
            "evidence_role",
            "source_type",
            "research_roles",
            "edition",
            "layers",
            "asset_outcome",
            "page_outcome",
            "document_outcome",
            "duplicates",
            "tokens",
            "characters",
            "spans",
            "block_status",
            "page_status",
            "structured",
            "method",
            "mixed",
            "reviews",
            "pharma",
        )
    }
    selected["evaluation"] = read("final-eval.json")
    selected["samples"] = read("samples.json")
    Path("docs/reports/measurements.json").write_text(
        json.dumps(selected, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    metrics(Path(sys.argv[1]))
