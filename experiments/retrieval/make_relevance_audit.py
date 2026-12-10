import json
import sys
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[2]

RESULTS = (
    ROOT / "experiments" / "retrieval" /
    "results" / "multilingual_results.json"
)

data = json.loads(RESULTS.read_text(encoding="utf-8"))

printed_queries = set()
# Optionally inspect just one query at a time.
requested_id = sys.argv[1] if len(sys.argv) > 1 else None

records = [
    row for row in data
    if requested_id is None or row["query_id"] == requested_id
]

if not records:
    raise SystemExit("No matching query ID found.")

for record in records:
    if record["query_id"] in printed_queries:
        continue

    printed_queries.add(record["query_id"])

    print("\n" + "=" * 75)
    print("QUERY ID:", record["query_id"])
    print("LANGUAGE:", record["query_language"])
    print("QUESTION:", record["query"])
    print("=" * 75)

    unique = {}

    for result in records:
        if result["query_id"] != record["query_id"]:
            continue

        for passage in result.get("results", []):

            cid = str(passage.get("chunk_id", ""))

            if not cid:
                continue

            if cid not in unique:
                unique[cid] = passage
                unique[cid]["_appearances"] = []

            unique[cid]["_appearances"].append(
                f"{result['method']} rank {passage['rank']}"
            )

    ordered = sorted(
        unique.values(),
        key=lambda p: (
            min(
                int(x.split("rank ")[1])
                for x in p["_appearances"]
            ),
            p["chunk_id"]
        )
    )

    print("UNIQUE CANDIDATE PASSAGES:", len(ordered))

    for p in ordered:

        citations = p.get("citations") or p.get("spans") or []
        page = "Unknown"

        if citations:
            page = (
                citations[0].get("printed_page_label")
                or citations[0].get("page_index")
                or "Unknown"
            )

        text = " ".join(
            (p.get("text") or p.get("retrieval_text") or "").split()
        )

        print("\n" + "-" * 65)
        print("CHUNK ID:", p["chunk_id"])
        print("METHODS:", ", ".join(p["_appearances"]))
        print("DOCUMENT:", p.get("title") or p.get("title_as_published"))
        print("ISSUER:", p.get("issuer") or p.get("issuer_name"))
        print("LANGUAGE:", p.get("document_language") or p.get("language_tag"))
        print("SECTION:", p.get("section") or p.get("heading"))
        print("PAGE:", page)
        print("TEXT:", text[:280])