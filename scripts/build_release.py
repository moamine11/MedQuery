"""Build R1 from the read-only snapshot and frozen, receipt-verified outputs."""

from collections import Counter, defaultdict
from pathlib import Path
import argparse, hashlib, json, re, struct, zipfile, math
from ingestion.academic_policy import (
    OWNER_DECLARATION,
    processing_decision,
    manifest_processing_decision,
)
from ingestion.chunking import ACCEPTED_KINDS, validate_chunk_citations
from ingestion.embeddings import get_model_spec, input_digest, format_passage_input

from scripts.audit_hpc_export import require

SPEC = get_model_spec()
TEMP = re.compile(
    r"\b(NICE|IDSA|ESC|Infectious Diseases Society of America|European Society of Cardiology|National Institute for Health and Care Excellence)\b|nice\.org\.uk|idsociety\.org|escardio\.org",
    re.I,
)
DOSE = re.compile(
    r"\d[\s.,\d/–-]*(?:m[gGlL]|[µμu]g|mcg|g|kg|mmol|iu|ui|units?|ml|meq|ملغ|مغ|مل|غ|وحدة)\b|\d\s*[%٪]|\b(?:dosage|posologie|dose[s]?|جرعة)\b",
    re.I,
)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def policy(doc):
    def node(level):
        return {**doc[level], "reuse": {"use_status": doc[level + "_status"]}}

    return processing_decision(
        node("version"), node("asset"), batch_authorization=doc["batch"]
    ).eligible


def reasons(c, pages, doc):
    reasons = set()
    lang = c["language_tag"]
    text = c["retrieval_text"]
    if lang not in ("ar", "fr", "en"):
        reasons.add(
            "language_unknown" if lang in ("und", "mul", "mixed") else "language_out"
        )
    if (
        lang == "ar"
        and not re.search("[ء-ي]", text)
        or lang in ("fr", "en")
        and not re.search("[a-zA-Z]", text)
    ):
        reasons.add("script_mismatch")
    if re.search(r"�|[\x00-\x08\x0b\x0c\x0e-\x1f]|\(cid:\d+\)|Ã©|â€™", text):
        reasons.add("encoding")
    if DOSE.search(text):
        reasons.add("quantity_or_dose")
    if (
        doc["evidence_role"] in ("historical", "administrative")
        or doc.get("role") != "primary"
    ):
        reasons.add("context_only")
    if re.search(
        r"\b(?:tableau|table|figure|algorithm|algorithme|flowchart|diagram|fig\.)\s*\d|الجدول|الشكل",
        text,
        re.I,
    ):
        reasons.add("visual_dependency")
    rest = text
    for s in c["spans"]:
        p = pages[s["physical_page"]]
        block = p["_blocks"].get(s["source_anchor"])
        if (
            not block
            or block["status"] != "extracted"
            or block["kind"] not in ACCEPTED_KINDS
            or not block.get("continuity_group")
            or block["block_key"] in p["_held"]
        ):
            reasons.add("block_review")
            continue
        a, b = s["char_start"], s["char_end"]
        if not block["char_start"] <= a < b <= block["char_end"] or not block.get(
            "normalized_range"
        ):
            reasons.add("offset")
            continue
        if p["selected_candidate"] not in ("native", "pymupdf") and (
            lang == "ar" or re.search(r"\d", p["source_text"][a:b])
        ):
            reasons.add("ocr_sensitive")
        if p["language"] != lang:
            reasons.add("language_conflict")
        segs = p["_map"].get(s["source_anchor"], [])
        pieces = []
        for m in segs:
            l, r = m["source_start"], m["source_end"]
            if l >= b or r <= a:
                continue
            u, v = m["normalized_start"], m["normalized_end"]
            if m["mode"] == "identity":
                u += max(0, a - l)
                v -= max(0, r - b)
            pieces.append(p["normalized_text"][u:v])
        piece = "".join(pieces).strip()
        if not piece or not rest.startswith(piece):
            reasons.add("normalization")
            continue
        rest = rest[len(piece) :].lstrip()
    if rest:
        reasons.add("normalization")
    return sorted(reasons)


def runs(z, archive):
    base = Path("data/ingestion/v2/academic-policy-2026-12-03-final")
    for root in (
        Path("data/ingestion/phase9/results"),
        base,
        base / "prior-restorations",
    ):
        yield str(root), root, None
    files = sorted(archive.glob("medquery_v2_batch_*_results.zip"))
    require(len(files) == 4, "baseline batches")
    for path in files:
        with zipfile.ZipFile(path) as f:
            yield path.name, zipfile.Path(f), None
    for phase in json.loads(z.read("EXPORT_MANIFEST.json"))["phases"]:
        for b in phase["batches"]:
            root = zipfile.Path(z, b["archive_run_dir"] + "/")
            yield b["archive_run_dir"], root, b


def baseline(path):
    docs = {}
    pages = {}
    chunks = Counter()
    with path.open() as f:
        for line in f:
            row = json.loads(line)
            if isinstance(row, dict):
                if row["kind"] != "asset":
                    break
                meta = row["meta"] or {}
                role = meta.get("phase2_classification", "")
                row.update(
                    batch=OWNER_DECLARATION,
                    evidence_role=(
                        "historical"
                        if "historical" in role
                        else (
                            "administrative"
                            if "administrative" in role
                            else (
                                "clinical_candidate"
                                if "clinical" in role
                                else "supporting"
                            )
                        )
                    ),
                    currency_status="unverified",
                    logical="db:" + str(row["document_id"]),
                    source_type=meta.get("collection", "workbook"),
                )
                require(policy(row), "baseline policy")
                docs[row["sha"]] = row
            elif row[0] == "page":
                pages[row[1], row[2]] = row[3]
            else:
                chunks[tuple(row[1:5]) + (dump(row[5]),)] += 1
    require(
        (len(docs), len(pages), sum(chunks.values())) == (160, 9948, 21900), "snapshot"
    )
    return docs, pages, chunks


def prepare(work, archive, export):
    from ingestion.storage import _validate_page_and_chunk_invariants

    docs, dbpages, dbchunks = baseline(work / "baseline.jsonl")
    require(
        digest(export)
        == "83e87a20919a9557c50330e4b234625def395b84d6b43fe2c6d22ec8404e4428",
        "audit binding",
    )
    with zipfile.ZipFile(export) as z:
        scope = {
            r["sha256"]: r
            for r in json.loads(z.read("phases/v9/runner/scope_v6.json"))["records"]
        }
        reg = json.loads(z.read("phases/v10/state/retention_register.json"))
        temporary = {h for x in reg["batches"] for h in x["asset_sha256"]}
        require(
            len(temporary) == 97 and reg["delete_after_project_presentation"],
            "register",
        )
        (work / "register.json").write_bytes(
            z.read("phases/v10/state/retention_register.json")
        )
        for name, root, batch in runs(z, archive):
            print("validating", name[:24], flush=True)

            def read(path):
                return json.loads((root / path).read_bytes())

            def rows(path):
                with (root / path).open("rb") as f:
                    for line in f:
                        yield json.loads(line)

            if batch:
                selection = read("reviewed_selection.json")
                for item in selection["eligible_assets"]:
                    h = item["sha256"]
                    require(
                        h not in docs and manifest_processing_decision(item).eligible,
                        "manifest",
                    )
                    cat = next(
                        (
                            x["record"]
                            for x in item["catalogue_evidence"]
                            if x["record"].get("sha256") == h
                        ),
                        {},
                    )
                    doc = dict(
                        sha=h,
                        asset={},
                        version={
                            k: item[k]
                            for k in (
                                "academic_authorization",
                                "processing_restrictions",
                            )
                        },
                        batch=OWNER_DECLARATION,
                        asset_status=item["asset_use_status"],
                        version_status=item["document_use_status"],
                        title=item["title"],
                        publisher=item["source_authority"],
                        source_type=item["collection"],
                        logical=item["collection"] + ":" + item["record_id"],
                        role=item["asset_role"],
                        meta=item,
                        evidence_role=item["evidence_role"],
                        currency_status=item["currency_status"],
                        published_on=cat.get("publication_date"),
                        edition_label=cat.get("edition"),
                        specialty=cat.get("primary_domain"),
                        approval_hash=Path(name).name.split("-")[0],
                    )
                    require(policy(doc), "HPC policy")
                    docs[h] = doc
            require(read("embed/embedding_model.json") == SPEC, "model fingerprint")
            grouped = defaultdict(list)
            queues = defaultdict(list)
            emb = {}
            chunks = defaultdict(list)
            for q in rows("extract/review_queue.jsonl"):
                queues[q["asset_sha256"], q["physical_page"]].append(q)
            for c in rows("chunk/chunks.jsonl"):
                chunks[c["asset_sha256"]].append(c)
            for e in rows("embed/chunk_embeddings.jsonl"):
                require(e["chunk_id"] not in emb, "duplicate vector")
                emb[e["chunk_id"]] = e
            for p in rows("extract/pages.jsonl"):
                grouped[p["asset_sha256"]].append(p)
            if batch:
                require(set(grouped) == set(batch["source_sha256"]), "batch membership")
            for h, pp in grouped.items():
                d = docs[h]
                cc = chunks.pop(h, [])
                require("run" not in d, "duplicate asset")
                if batch:
                    require(
                        all(
                            p["asset_key"] == d["meta"]["asset_key"]
                            and p["record_id"] == d["meta"]["record_id"]
                            for p in pp
                        )
                        and len(pp) == d["meta"]["pages"],
                        "selection identity",
                    )
                aliases = (
                    scope[h]["baseline"]["paths"]
                    if not batch
                    else d["meta"]["original_paths"]
                )
                aliases = list(dict.fromkeys(aliases))
                matches = [
                    x
                    for x in aliases
                    if x.startswith("data/raw/")
                    and ".." not in Path(x).parts
                    and Path(x).is_file()
                    and digest(Path(x)) == h
                ]
                require(matches, "raw source " + h)
                d.update(
                    paths=aliases,
                    verified_paths=matches,
                    run=name,
                    pages=len(pp),
                    temporary=h in temporary
                    or bool(
                        TEMP.search(
                            " ".join(
                                [
                                    str(d["publisher"]),
                                    str(d.get("official_url")),
                                    str(d.get("title")),
                                    *aliases,
                                ]
                            )
                        )
                    ),
                    release="R1",
                    eligible=True,
                )
                require(
                    sorted(p["physical_page"] for p in pp)
                    == list(range(1, len(pp) + 1)),
                    "page sequence",
                )
                require(not validate_chunk_citations(cc, pp), "citations")
                _validate_page_and_chunk_invariants(pp, cc, emb, SPEC)
                page_index = {}
                for p in pp:
                    n = p["physical_page"]
                    page_index[n] = p
                    if not batch:
                        require(
                            dbpages.pop((h, n)) == sha(p["source_text"].encode()),
                            "baseline page",
                        )
                    p["reviews"] = queues.pop((h, n), [])
                    p["_held"] = {q["component_key"] for q in p["reviews"]}
                    p["_blocks"] = {b["block_key"]: b for b in p["blocks"]}
                    p["_map"] = defaultdict(list)
                    for m in p["normalization_map"]:
                        p["_map"][m.get("block_key")].append(m)
                for c in cc:
                    e = emb.pop(c["chunk_id"])
                    v = e["embedding"]
                    require(
                        e["asset_sha256"] == h
                        and e["input_sha256"]
                        == input_digest(format_passage_input(c["retrieval_text"], SPEC))
                        and e["model_config_fingerprint"]
                        == SPEC["model_config_fingerprint"]
                        and abs(math.hypot(*v) - 1) < 0.001,
                        "embedding",
                    )
                    if not batch:
                        k = (
                            h,
                            e["input_sha256"],
                            c["language_tag"],
                            sha(struct.pack("!hh384f", 384, 0, *v)),
                            dump(
                                [
                                    [s["physical_page"], s["char_start"], s["char_end"]]
                                    for s in c["spans"]
                                ]
                            ),
                        )
                        require(dbchunks[k] > 0, "baseline chunk")
                        dbchunks[k] -= 1
                    c.update(
                        reasons=reasons(c, page_index, d),
                        text_hash=sha(c["retrieval_text"].encode()),
                        vector=v,
                        input_sha256=e["input_sha256"],
                        model=SPEC["model_config_fingerprint"],
                    )
                with (work / (h + ".jsonl")).open("w") as f:
                    for p in pp:
                        for k in ("_held", "_blocks", "_map"):
                            del p[k]
                        print(dump(p), file=f)
                (work / (h + ".chunks")).write_text("".join(dump(c) + "\n" for c in cc))
            require(not any((emb, queues, chunks)), "unmatched output")
        require(not dbpages and not +dbchunks and len(docs) == 503, "coverage")
        (work / "inventory.json").write_text(dump(docs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument(
        "--archive", type=Path, default=Path.home() / "Desktop/medquery_project_archive"
    )
    args = parser.parse_args()
    prepare(
        args.work,
        args.archive,
        next(args.work.parent.glob("medquery_codex_handover*.zip")),
    )
