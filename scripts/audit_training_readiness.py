"""Private R1 audit. Run from the repository with python -B -m scripts.audit_training_readiness."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import blake2b, sha256
from itertools import groupby
from pathlib import Path
import json
import math
import os
import re
import subprocess
import sys
import unicodedata
import zipfile

from ingestion.chunking import _sub_bbox, validate_chunk_citations
from ingestion.extraction.layout import valid_box
from scripts.build_release import DOSE, digest, dump, policy, reasons, require, sha

ROOT = Path(os.environ.get("MEDQUERY_PRIVATE", Path.home() / "MedQuery-private")).expanduser().resolve()
R1 = "2f39d51b2ff2187762e0ac46bf42e1280d208189e33cbddb4e15f8f9f85c2f54"
FROZEN = "56304fb6e4f166cf21c9d77e6b7bad3907bf08dc0ba0cb1e216a7fd432bd52da"
SEAL = "3257f7e057bfc1f0e91caa1d5ae9910104aa62f6704ab6d6d5cd1322f543e88f"
NLME = "5863a6ff6fb59f19d7490317bd1b78c7f2bd1953c26fb2a8a96ead95bbaaab1b"
VECTOR = re.compile(rb'"vector":\[[-+0-9.,Ee ]*\]')
AR = re.compile(r"[\u0621-\u063a\u0641-\u064a\u066e-\u06d3\ufb50-\ufdff\ufe70-\ufefc]")
TABLE = re.compile(r"\b(?:tables?|tableaux?|الجدول|جدول)\b", re.I)
OCR = {"tesseract", "paddle", "surya"}
STAGES = ("academic", "training_rights", "citation", "evaluation_source", "evaluation_direct",
          "evaluation_uncertain", "duplicate", "evidence", "numerical", "structural")


def rows(z, name, sums):
    """Hash original bytes while parsing. Skip dense vectors in compact R1 JSON."""
    h = sha256()
    with z.open(name) as stream:
        for line in stream:
            h.update(line)
            if name.endswith("chunks.jsonl"):
                line = VECTOR.sub(b'"vector":null', line, count=1)
            yield json.loads(line)
    require(h.hexdigest() == sums.pop(name), "member digest")


def normalized(text):
    return " ".join(text.casefold().split())


def shingles(text):
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())
    if len(words) < 10:
        return set()
    return {blake2b(" ".join(words[i:i+5]).encode(), digest_size=8).digest()
            for i in range(len(words)-4)}


class Similarity:
    """Prefix filtering for Jaccard >= 4/5. A qualifying pair shares a prefix key."""
    def __init__(self):
        self.postings = defaultdict(list)
        self.sets = {}

    def search(self, grams):
        candidates = set()
        for key in sorted(grams)[:len(grams)//5 + 1]:
            candidates.update(self.postings.get(key, ()))
        for other in sorted(candidates):
            ref = self.sets[other]
            if 5 * min(len(ref), len(grams)) < 4 * max(len(ref), len(grams)):
                continue
            common = len(ref & grams)
            union = len(ref) + len(grams) - common
            if 5 * common >= 4 * union:
                yield other, round(common / union, 5)

    def add(self, key, grams):
        if grams:
            self.sets[key] = grams
            for token in sorted(grams)[:len(grams)//5 + 1]:
                self.postings[token].append(key)


def source_keys(a):
    """Use explicit identity links and conservative same-publisher title families."""
    keys = {("logical", a["logical"])}
    for field in ("identity_key", "document_id", "translation_of_id"):
        if a.get(field):
            keys.add(("document_id" if field == "translation_of_id" else field, a[field]))
    title = normalized(a.get("title") or "")
    publisher = normalized(a.get("publisher") or "")
    if title and publisher:
        keys.add(("title", publisher, title))
        if a.get("edition_label"):
            keys.add(("edition", publisher, title, a["edition_label"]))
        stem = re.sub(r"\b(?:19|20)\d\d\b|\b(?:edition|édition|version|v)\s*\d+\b", "", title)
        stem = " ".join(re.findall(r"\w+", stem))
        if len(stem) >= 15:
            keys.add(("family", publisher, stem))
    return keys


def span_overlap(s, t):
    return (s["physical_page"] == t["physical_page"]
            and max(s["char_start"], t["char_start"]) < min(s["char_end"], t["char_end"]))


class Evaluation:
    def __init__(self, benchmark, assets):
        self.records = [r["evidence"] for r in benchmark]
        self.norms = [normalized(e["text"]) for e in self.records]
        self.index = Similarity()
        self.keys = defaultdict(set)
        self.matched = set()
        for i, e in enumerate(self.records):
            for k in source_keys(assets[e["asset"]]):
                self.keys[k].add(i)
            self.index.add(i, shingles(e["text"]))
        self.sources = {e["asset"] for e in self.records}

    def match(self, a, c, grams):
        hits = defaultdict(set)
        for key in source_keys(a):
            if key in self.keys:
                hits[key[0]].update(self.keys[key])
        text = c["retrieval_text"]
        norm = normalized(text)
        for i, e in enumerate(self.records):
            if a["sha"] == e["asset"]:
                hits["asset"].add(i)
                if set(c["physical_pages"]).intersection(e["pages"]):
                    hits["page"].add(i)
                if any(span_overlap(s, t) for s in c["spans"] for t in e["spans"]):
                    hits["span"].add(i)
                if c["chunk_id"] == e["chunk"]:
                    hits["chunk"].add(i)
                    if text == e["text"] and c["spans"] == e["spans"] and c["decision"] == "research":
                        self.matched.add(i)
            if text == e["text"]:
                hits["exact"].add(i)
            if norm == self.norms[i]:
                hits["normalized"].add(i)
        near = {i: score for i, score in self.index.search(grams) if i not in hits.get("normalized", ())}
        if near:
            hits["near"].update(near)
        return {k: sorted(v) for k, v in hits.items()}, near


def prep(p):
    p["_blocks"] = {b["block_key"]: b for b in p["blocks"]}
    p["_held"] = {r["component_key"] for r in p["reviews"]}
    p["_map"] = defaultdict(list)
    for m in p["normalization_map"]:
        p["_map"][m.get("block_key")].append(m)
    return p


def cite(c, pages, asset):
    cited = [pages[n] for n in {s["physical_page"] for s in c["spans"]} if n in pages]
    errors = {code for _, code in validate_chunk_citations([c], cited)}
    if c["asset_sha256"] != asset["sha"] or any(
            p["asset_sha256"] != asset["sha"] or
            any(p.get(k) != c.get(k) for k in ("record_id", "revision_key", "asset_key"))
            for p in cited):
        errors.add("identity")
    if set(c["physical_pages"]) != {s["physical_page"] for s in c["spans"]}:
        errors.add("page_list")
    if sha(c["retrieval_text"].encode()) != c["text_hash"]:
        errors.add("text_hash")
    for s in c["spans"]:
        p = pages.get(s["physical_page"])
        if not p:
            continue
        key = s["source_anchor"]
        b = p["_blocks"].get(key)
        if not b or not valid_box(b["bbox"]) or not (
                0 <= b["char_start"] <= s["char_start"] < s["char_end"] <= b["char_end"] <= len(p["source_text"])):
            errors.add("block_bounds")
            continue
        if not intersection(s["bbox"], b["bbox"]):
            errors.add("disjoint_box")
        elif any(abs(x-y) > 1e-5 for x, y in zip(s["bbox"], _sub_bbox(
                b, p["source_text"], s["char_start"], s["char_end"]))):
            errors.add("box_reconstruction")
        bounds = b.get("normalized_range")
        maps = p["_map"].get(key, [])
        if not bounds or not maps:
            errors.add("unsupported_map")
            continue
        lo, hi = bounds
        if not 0 <= lo < hi <= len(p["normalized_text"]):
            errors.add("normalized_range")
        for m in maps:
            i, j = m["source_start"], m["source_end"]
            x, y = m["normalized_start"], m["normalized_end"]
            if not (b["char_start"] <= i < j <= b["char_end"] and lo <= x < y <= hi):
                errors.add("map_bounds")
            if m["mode"] == "identity" and p["source_text"][i:j] != p["normalized_text"][x:y]:
                errors.add("identity_map")
    # Release code reconstructs normalized pieces from source offsets in citation order.
    flags = set(reasons(c, pages, asset)) if not errors else set()
    errors.update(flags & {"offset", "normalization"})
    if "block_review" in flags:
        errors.add("unsupported_block")
    return errors, flags, cited


def intersection(a, b):
    if not valid_box(a) or not valid_box(b):
        return 0
    return (max(0, min(a[2], b[2])-max(a[0], b[0])) *
            max(0, min(a[3], b[3])-max(a[1], b[1])) / ((a[2]-a[0])*(a[3]-a[1])))


def warnings(text, lang):
    flags = set()
    ar = len(AR.findall(text))
    latin = len(re.findall(r"[a-zA-ZÀ-ÖØ-öø-ÿ]", text))
    if re.search(r"�|[\x00-\x08\x0b\x0c\x0e-\x1f]|\(cid:\d+\)|Ã©|â€™", text):
        flags.add("corruption")
    if lang == "ar" and not ar or lang in ("en", "fr") and not latin:
        flags.add("script_mismatch")
    if lang == "ar" and latin > ar:
        flags.add("latin_dominant")
    if lang != "ar" and ar > latin:
        flags.add("arabic_dominant")
    if re.search(r"[\ufb50-\ufdff\ufe70-\ufefc]", text):
        flags.add("presentation_forms")
    if re.search(r"[\u202a-\u202e\u2066-\u2069]", text):
        flags.add("bidi_controls")
    if re.search(r"\d", text):
        flags.add("digits")
    if re.search(r"[0-9][٠-٩۰-۹]|[٠-٩۰-۹][0-9]|\d[.,٫]{2,}\d|\d�|�\d", text):
        flags.add("number_anomaly")
    if DOSE.search(text):
        flags.add("dose")
    return flags


def layout(p):
    tags = [k for k in ("tables", "figures") if p[k]]
    if p["routing"].get("column_boundaries"):
        tags.append("columns")
    return "+".join(tags) or "no_detected_structure"


def risk(c, cited):
    text = c["retrieval_text"]
    flags = warnings(text, c["language_tag"])
    review = {r["code"] for p in cited for r in p["reviews"]}
    if any(p["selected_candidate"] in OCR for p in cited):
        flags.add("ocr")
    if any(p["status"] == "needs_review" for p in cited):
        flags.add("review_page")
    if review & {"unverified_reading_order", "suspect_text_layer"}:
        flags.add("order_or_layer")
    if review & {"critical_token_disagreement", "ocr_critical_text_requires_source_check"}:
        flags.add("critical_page")
    if review & {"unverified_reading_order", "vertical_text_order_unverified"}:
        flags.add("reading_order")
    if "suspicious_glyphs" in review:
        flags.add("glyph_page")
    if any(p["tables"] for p in cited):
        flags.add("table_page")
    if any(p["figures"] for p in cited):
        flags.add("figure_page")
    if any(p["routing"].get("column_boundaries") for p in cited):
        flags.add("columns")
    if TABLE.search(text):
        flags.add("table_reference")
    if re.search(r"\b(?:figure|fig\.|algorithm|algorithme|الشكل|خوارزمية)\b", text, re.I):
        flags.add("visual_reference")
    if c.get("table_id") or any(s["table_cells"] for s in c["spans"]):
        flags.add("table_link")
    for p in cited:
        for s in c["spans"]:
            if s["physical_page"] != p["physical_page"]:
                continue
            for name in ("tables", "figures"):
                if any(intersection(s["bbox"], t.get("bbox")) >= .5 for t in p[name]):
                    flags.add(name[:-1] + "_overlap")
    if flags & {"table_link", "table_overlap", "table_reference"}:
        flags.add("possible_table_dependency")
    return flags, review


def permissions(a):
    ok = policy(a)
    if not ok or a["eligible"] is not True:
        return ok, "blocked" if not ok else "unresolved", "unresolved"
    if a.get("temporary"):
        return ok, "temporary_excluded", "deletion_trigger"
    return ok, "internal_academic", "internal_scope_only"


def assess(row):
    flags, hits = set(row["risk"]), set(row["evaluation"])
    reject = {
        "academic": not row["academic"],
        "training_rights": row["rights"] != "internal_academic",
        "citation": bool(row["citation"]),
        "evaluation_source": bool(hits & {"asset", "logical", "identity_key", "document_id",
                                          "title", "edition", "family"}),
        "evaluation_direct": bool(hits & {"chunk", "page", "span", "normalized", "exact"}),
        "evaluation_uncertain": "near" in hits,
        "duplicate": bool(row["duplicates"]),
        "evidence": bool(flags & {"ocr", "corruption", "script_mismatch", "bidi_controls",
                                  "latin_dominant", "arabic_dominant", "presentation_forms",
                                  "order_or_layer", "fragment", "release_warning", "critical_page", "reading_order", "glyph_page"}),
        "numerical": bool(flags & {"digits", "dose", "number_anomaly"}),
        "structural": bool(flags & {"possible_table_dependency", "figure_overlap", "visual_reference",
                                    "columns"}),
    }
    failed = [k for k in STAGES if reject[k]]
    blocked = (row["decision"] != "research" or row["rights"] in {"blocked", "temporary_excluded"}
               or any(reject[k] for k in ("academic", "citation", "evaluation_source", "evaluation_direct"))
               or "normalized" in row["duplicates"])
    row["failed"] = failed
    row["quality_qualified"] = not any(reject[k] for k in ("citation", "evidence", "numerical", "structural"))
    row["category"] = ("blocked_or_excluded" if blocked else
                       "targeted_verification" if failed else "candidate_for_training_review")


def distribution(values):
    x = sorted(values)
    if not x:
        return {"n": 0}
    return dict(n=len(x), total=sum(x), min=x[0], median=x[(len(x)-1)//2],
                p95=x[math.ceil(.95*len(x))-1], max=x[-1])


def combo(items):
    return "+".join(sorted(set(items))) or "none"


def tally(records, *keys):
    return Counter("|".join(str(r[k]) for k in keys) for r in records)


def expanded(records, key):
    return Counter(k for r in records for k in r[key])


def summary(records):
    return dict(n=len(records), language=tally(records, "language"), role=tally(records, "role"),
                source=tally(records, "asset"), source_type=tally(records, "source_type"),
                asset_role=tally(records, "asset_role"), topics=expanded(records, "topics"), engine=tally(records, "engine"),
                layout=tally(records, "layout"), citation=expanded(records, "citation"),
                citation_failures=sum(bool(r["citation"]) for r in records),
                risks=expanded(records, "risk"), reasons=expanded(records, "reasons"),
                characters=distribution(r["characters"] for r in records),
                stored_tokens=distribution(r["tokens"] for r in records))


def waterfall(records, stages=STAGES):
    out = {"start": len(records)}
    for key in stages:
        records = [r for r in records if key not in r["failed"]]
        out[key] = len(records)
    return out


def arabic(records):
    tagged = [r for r in records if r["language"] == "ar"]
    result = {"tagged": len(tagged), "non_ar_tag_arabic_dominant": tally(
        [r for r in records if "arabic_dominant" in r["risk"]], "layer", "decision"),
        "document_page_tag_agree": sum(r["document_language"] == r["page_language"] == "ar" for r in tagged),
        "script_mismatch_by_source": tally([r for r in tagged if "script_mismatch" in r["risk"]],
                                           "asset", "document_language", "page_language"),
        "by_source_engine_layout_decision": tally(tagged, "layer", "asset", "engine", "layout", "decision"),
        "tag_alignment": tally(tagged, "document_language", "page_language", "decision")}
    for state in ("research", "review", "alias", "excluded"):
        group = [r for r in tagged if r["decision"] == state]
        result[state] = dict(n=len(group), reasons=expanded(group, "reasons"),
                             combinations=Counter(combo(r["reasons"]) for r in group),
                             warnings=expanded(group, "risk"), page_reviews=expanded(group, "page_reviews"),
                             multiple_reasons=sum(len(r["reasons"]) > 1 for r in group),
                             layers=tally(group, "layer"))
    return result


def target_page(p, passages):
    grids = [dict(engine=g.get("engine"), rows=g.get("row_count"), columns=g.get("col_count"),
                  cells=len(g.get("cells") or []), bbox=g.get("bbox"))
             for t in p["tables"] for g in (t.get("grid") or {}).get("candidates", [])]
    return dict(engine=p["selected_candidate"], language=p["language"], status=p["status"],
                layout=layout(p), route=p["routing"]["route"], candidates=p["candidate_keys"],
                reviews=Counter(r["code"] for r in p["reviews"]), visual_keys=list(p["visual_candidates"]),
                table_boxes=[t["bbox"] for t in p["tables"]], grids=grids,
                blocks=Counter(b["status"] for b in p["blocks"]), characters=len(p["source_text"]),
                passages=tally(passages, "decision"), reasons=expanded(passages, "reasons"))


def read_layer(z, layer, sums, assets, evaluation, counts, target):
    chunks = defaultdict(list)
    for c in rows(z, layer+"/chunks.jsonl", sums):
        chunks[c["asset_sha256"]].append(c)
    seen = set()
    stream = rows(z, layer+"/pages.jsonl", sums)
    for h, group in groupby(stream, key=lambda p: p["asset_sha256"]):
        a = assets[h]
        require(h not in seen and a["temporary"] == (layer == "temporary"), "page layer")
        seen.add(h)
        meta = a.get("meta") or {}
        topics = [a.get("specialty")] + (a.get("topics") or []) + (meta.get("target_categories") or [])
        topics = sorted({str(k) for k in topics if k}) or ["unknown"]
        doclang = a.get("language_tag") or meta.get("language") or "unknown"
        ok, rights, retention = permissions(a)
        require(ok and a["eligible"] is True, "ineligible source in pinned R1")
        pages = {}
        for p in group:
            n = p["physical_page"]
            require(n not in pages and n >= 1, "page identity")
            pages[n] = prep(p)
            for key, val in (("method", p["selected_candidate"]), ("layout", layout(p)),
                             ("route", p["routing"]["route"]), ("status", p["status"]),
                             ("language", p["language"]), ("asset", h)):
                counts[key][val or "none"] += 1
        require(len(pages) == a["pages"], "page count")
        by_page = defaultdict(list)
        for c in chunks.pop(h, []):
            errors, flags, cited = cite(c, pages, a)
            risks, reviews = risk(c, cited)
            text = c["retrieval_text"]
            if len(re.findall(r"[^\W\d_]+", text)) < 5:
                risks.add("fragment")
            if flags - set(c["reasons"]):
                risks.add("release_warning")
            grams = shingles(text)
            hits, near = evaluation.match(a, c, grams)
            row = dict(layer=layer, asset=h, chunk=c["chunk_id"], pages=c["physical_pages"],
                       role=a["evidence_role"], asset_role=a["role"], source_type=a["source_type"], topics=topics,
                       language=c["language_tag"], document_language=doclang,
                       page_language=combo(p["language"] for p in cited),
                       engine=combo(p["selected_candidate"] for p in cited),
                       layout=combo(layout(p) for p in cited), decision=c["decision"],
                       reasons=sorted(set(c["reasons"])), page_reviews=sorted(reviews),
                       academic=ok, rights=rights, retention=retention, risk=sorted(risks),
                       citation=sorted(errors), evaluation=hits, near_evaluation=near,
                       text_hash=c["text_hash"], normalized=sha(normalized(text).encode()),
                       tokens=c["token_count"], characters=len(text), duplicates={},
                       spans=len(c["spans"]), cell_spans=sum(bool(s["table_cells"]) for s in c["spans"]))
            for n in row["pages"]:
                by_page[n].append(row)
            yield row, grams
        if h == NLME:
            target.update(asset=h, filename="DZ-NLME-AR.pdf", language=doclang,
                          content_languages=meta.get("content_languages"), page_count=len(pages),
                          pages={n: target_page(p, by_page[n]) for n, p in pages.items()})
    require(not chunks, "orphan chunk group")


def duplicates(records):
    """Compare core research in priority order. Earlier lower-risk representatives win."""
    index = Similarity()
    seen = {}
    for r, grams in sorted(records, key=lambda pair: (len(pair[0]["failed"]), pair[0]["chunk"])):
        if r["normalized"] in seen:
            r["duplicates"]["normalized"] = seen[r["normalized"]]
        else:
            near = next(index.search(grams), None)
            if near:
                r["duplicates"]["near"] = near
            index.add(r["chunk"], grams)
            seen[r["normalized"]] = r["chunk"]
        assess(r)


def overlap(records):
    sources = {"asset", "logical", "identity_key", "document_id", "title", "edition", "family"}
    return dict(n=len(records), matches=expanded(records, "evaluation"),
                source_union=sum(bool(sources.intersection(r["evaluation"])) for r in records),
                near_only=sum(set(r["evaluation"]) == {"near"} for r in records),
                any_match=sum(bool(r["evaluation"]) for r in records))


def opportunities(records, target):
    held = [r for r in records if r["layer"] == "core" and r["decision"] == "review"
            and not r["evaluation"] and not r["citation"]]
    groups = {}
    for name, allowed, effort in [
        ("arabic_ocr_only", {"ocr_sensitive"}, "medium"),
        ("language_and_order", {"script_mismatch", "language_unknown", "page_order_or_layer"}, "low to medium"),
        ("numeric_source_check", {"quantity_or_dose", "ocr_sensitive"}, "medium"),
        ("visual_structure", {"visual_dependency", "page_order_or_layer", "ocr_sensitive"}, "high")]:
        pool = [r for r in held if r["reasons"] and set(r["reasons"]) <= allowed
                and (name != "arabic_ocr_only" or r["language"] == "ar")
                and (name != "visual_structure" or "visual_dependency" in r["reasons"])]
        groups[name] = dict(upper_bound=len(pool), arabic=sum(r["language"] == "ar" for r in pool),
                            assets=len({r["asset"] for r in pool}), effort=effort,
                            allowed_reasons=sorted(allowed))
    return dict(nlme=target, eligible_for_triage=len(held), opportunities=groups,
                caveat="Screening counts only. No verified errors, recoveries or promotions inferred.")


def run():
    archive = ROOT/"R1/medquery_final_corpus.zip"
    frozen = ROOT/"task4/frozen.json"
    require(archive.stat().st_size == 455210153 and digest(archive) == R1, "R1 identity")
    require(digest(frozen) == FROZEN and digest(ROOT/"task4/seal.json") == SEAL, "Task 4 identity")
    bench = json.loads(frozen.read_bytes())
    require(bench["archive"] == R1 and len(bench["rows"]) == 66, "benchmark")
    records, core_pairs, assets, target = [], [], {}, {}
    layers = ("core", "temporary")
    counts = {k: defaultdict(Counter) for k in layers}
    authorization = {}
    with zipfile.ZipFile(archive) as z:
        sums = {n: h for h, n in (line.split() for line in z.read("SHA256SUMS").decode().splitlines())}
        require(len(sums) == 32 and len(z.namelist()) == 33 and
                set(sums) | {"SHA256SUMS"} == set(z.namelist()), "membership")
        stats = json.loads(z.read("statistics.json"))
        for layer in layers:
            aa = list(rows(z, layer+"/assets.jsonl", sums))
            for a in aa:
                require(a["sha"] not in assets and a.get("temporary", False) == (layer == "temporary"), "layer")
                assets[a["sha"]] = a
            authorization[layer] = dict(assets=len(aa), stored=sum(a["eligible"] for a in aa),
                canonical=sum(policy(a) for a in aa), mismatch=sum(policy(a) != a["eligible"] for a in aa),
                training=Counter(permissions(a)[1] for a in aa), retention=Counter(permissions(a)[2] for a in aa))
        require(set(json.loads(z.read("temporary/removal.json"))) ==
                {h for h, a in assets.items() if a.get("temporary")}, "removal register")
        evaluation = Evaluation(bench["rows"], assets)
        for layer in layers:
            for r, grams in read_layer(z, layer, sums, assets, evaluation, counts[layer], target):
                assess(r)
                records.append(r)
                if layer == "core" and r["decision"] == "research":
                    core_pairs.append((r, grams))
            print(layer, sum(counts[layer]["method"].values()), "pages processed", flush=True)
        for n, expected in sums.items():
            with z.open(n) as f:
                require(sha256_stream(f) == expected, "internal integrity")
    require(len(evaluation.matched) == 66, "benchmark evidence joins")
    require(set(target["pages"]) >= {4, 6, 15}, "NLME")
    duplicates(core_pairs)
    core = [r for r, _ in core_pairs]
    research = [r for r in records if r["decision"] == "research"]
    require(len(core) == 15918 and len(records) == 40378 and tally(records, "decision") == stats["outcome"]
            and tally(records, "language") == stats["language"]
            and tally(research, "language") == stats["research_languages"]
            and counts["core"]["method"] + counts["temporary"]["method"] == stats["method"]
            and len({r["text_hash"] for r in records}) == stats["duplicates"]["unique_exact"]
            and len({r["normalized"] for r in records}) == stats["duplicates"]["unique_case_space"],
            "R1 reconciliation")
    categories = tally(core, "category")
    flow = waterfall(core)
    require(sum(categories.values()) == len(core) and
            flow["structural"] == categories["candidate_for_training_review"], "waterfall")
    metrics = dict(authorization=authorization, pages=counts, decisions=tally(records, "layer", "decision"),
        all_passages=summary(records), research=summary(research), core_research=summary(core),
        by_layer_decision={layer+"|"+state: summary([r for r in records if r["layer"] == layer and
            r["decision"] == state]) for layer in layers for state in stats["outcome"]},
        arabic=arabic(records), spans=sum(r["spans"] for r in records),
        cell_spans=sum(r["cell_spans"] for r in records), waterfall=flow,
        rejections=expanded(core, "failed"), categories=categories,
        category_language_role=tally(core, "category", "language", "role"),
        quality_qualified=sum(r["quality_qualified"] for r in core),
        independent_of_rights=waterfall(core, STAGES[2:])["structural"],
        candidate_risks=expanded([r for r in core if r["category"] == "candidate_for_training_review"], "risk"),
        corpus_duplicates=stats["duplicates"], duplicate_types=expanded(core, "duplicates"), rights=tally(core, "rights"))
    leaks = dict(records=len(evaluation.matched), sources=len(evaluation.sources),
                 splits=Counter(r["split"] for r in bench["rows"]),
                 all_passages=overlap(records), core_research=overlap(core),
                 benchmark_by_layer=Counter(r["evidence"]["group"] for r in bench["rows"]),
                 by_layer_decision={key: overlap([r for r in records if r["layer"]+"|"+r["decision"] == key])
                                    for key in metrics["decisions"]},
                 uncertain=[dict(asset=r["asset"], chunk=r["chunk"], scores=r["near_evaluation"])
                            for r in records if set(r["evaluation"]) == {"near"}])
    return records, metrics, leaks, opportunities(records, target)


def sha256_stream(stream):
    h = sha256()
    for part in iter(lambda: stream.read(1048576), b""):
        h.update(part)
    return h.hexdigest()


def report(m, leaks, opp):
    ar = m["arabic"]
    held = ar["review"]
    core = m["core_research"]
    pool = m["categories"]["candidate_for_training_review"]
    match = leaks["core_research"]
    counts = match["matches"]
    risks = core["risks"]
    nlme = opp["nlme"]
    groups = opp["opportunities"]
    lines = ["# MedQuery Stage A — R1 readiness for grounded Qwen3.5-9B fine-tuning", "",
        "## Decision", "",
        f"**A. Begin private dataset preparation and human review only.** {pool:,} of 15,918 core "
        "research passages pass the provisional screen. R1 supplies citable passages, but cannot by itself "
        "establish grounded response correctness or suitability for fine-tuning. No examples were generated.",
        "",
        "**B. Prioritize Arabic script and order triage, targeted numeric checks and a small ruled-table "
        "validation pilot.** The evidence does not justify corpus-wide re-extraction.",
        "",
        "**C. Missing inputs.** Source PDFs, independently checked transcripts and cell annotations block "
        "accuracy claims and recovery validation. Full run logs are needed for engine comparisons. "
        "Before training, define the supervision format, grounding rubric, privacy review, target tokenizer "
        "budget, authorized storage and checkpoint lifecycle. These gaps do not prevent inventory work.",
        "",
        "**D. Coordinate with retrieval and evaluation.** Freeze source-family splits before sampling. "
        "Keep both pilot and test sources isolated, including translations and editions after manual linkage. "
        "Agree on citation keys, retrieval visibility and a separate unseen evaluation set. "
        "Keep temporary evidence and any derived artifacts subject to the removal register.", "",
        "## Integrity and scope", "",
        "R1 size and SHA-256, 32 member digests, all 66 frozen evidence joins and the Task 4 seal matched. "
        "Counts reconcile to R1 outcomes, languages, extraction methods and exact and case-space uniqueness. "
        "The pinned release has 21,113 pages and 40,378 passages. No vectors were needed.", "",
        "| Layer | Assets | Stored eligible | Canonical eligible | Mismatch | Pages | Research | Review | Alias | Excluded |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k, a in m["authorization"].items():
        values = [a["assets"], a["stored"], a["canonical"], a["mismatch"], sum(m["pages"][k]["method"].values())]
        values += [m["decisions"][k+"|"+d] for d in ("research", "review", "alias", "excluded")]
        lines.append(f"| {k} | " + " | ".join(map(str, values)) + " |")
    lines.extend(["", "The owner declaration and docs/ACADEMIC_ASSET_POLICY.md explicitly cover supervised "
        "internal non-commercial academic fine-tuning. The release policy adapter recomputes positive eligibility. "
        f"Unresolved core research training rights: {m['rights']['unresolved']}. "
        "Training scope does not grant indefinite derivative retention, external transfer, clinical use or deployment. "
        "All temporary assets are excluded due to the post-presentation deletion obligation. "
        "The private audit directory itself must follow applicable retention controls.", "",
        "## Core research waterfall", "",
        "The overlapping column counts each screen independently over 15,918 passages. Remaining counts "
        "apply the screens in order. These provisional audit decisions never change R1.", "",
        "| Screen | Overlapping flags | Removed here | Remaining |", "|---|---:|---:|---:|"])
    last = 15918
    for key, value in m["waterfall"].items():
        lines.append(f"| {key} | {m['rejections'][key]:,} | {last-value:,} | {value:,} |")
        last = value
    lines.extend(["", f"Quality alone passes {m['quality_qualified']:,} passages after citation, evidence, "
        f"numerical and structural checks. Including isolation and deduplication but ignoring permissions leaves "
        f"{m['independent_of_rights']:,}. All stored token counts use the release tokenizer.", "",
        "| Category | Language | Evidence role | Passages |", "|---|---|---|---:|"])
    for key, n in sorted(m["category_language_role"].items()):
        lines.append("| " + key.replace("|", " | ") + f" | {n:,} |")
    lines.extend(["", "Non-research, temporary, unauthorized, invalidly cited, source-held, directly overlapping "
        "and redundant normalized copies are blocked. Unresolved rights, uncertain similarity and other warnings "
        "require verification. Only core research passages without flags enter training review.", "",
        "Evidence warnings include selected OCR, fewer than five word runs, script or encoding anomalies, "
        "presentation forms, bidi controls, release inconsistencies and page-level order, glyph or critical-token "
        "warnings. Any digit, dose pattern or malformed number triggers numerical review, including dates and "
        "references. Structural review covers columns, table signals and figure overlap or mentions. "
        "A general review on an unrelated page component alone does not reject the passage. "
        f"{m['candidate_risks']['review_page']:,} remaining candidates cite a page under review.", "",
        "## Evidence and citation risk", "",
        f"Of 40,378 passages, {m['all_passages']['citation_failures']:,} failed at least one structural "
        f"check. Core research failures: {core['citation_failures']:,}. Checks cover source and page identity, "
        "span numbering, source boundaries, box validity and reconstruction (tolerance 0.00001), block and "
        "normalization ranges, identity maps, release reconstruction and text hashes. Structural agreement "
        "cannot establish accurate reading order, numerical truth or clinical validity.", "",
        "| Overlapping signal | All research (21,216) | Core research (15,918) |", "|---|---:|---:|"])
    for key in ("digits", "dose", "number_anomaly", "ocr", "critical_page", "review_page", "reading_order",
                "columns", "figure_page", "figure_overlap", "visual_reference", "table_page", "table_link",
                "table_overlap", "table_reference", "possible_table_dependency"):
        lines.append(f"| {key} | {m['research']['risks'][key]:,} | {risks[key]:,} |")
    lines.extend(["", f"Across {m['spans']:,} spans, {m['cell_spans']:,} have populated cell links. "
        "The number semantically dependent on tables is unknown. The possible-dependency union counts "
        "explicit links, table terms or a region covering at least half a span box. It can miss implicit "
        "dependencies and include incidental mentions. Page co-occurrence is a separate, broader signal.", "",
        "## Arabic investigation", "",
        f"{ar['tagged']:,} tagged passages include {ar['research']['n']:,} research and {held['n']:,} held for review. "
        f"{held['multiple_reasons']:,} held passages have multiple reasons. "
        f"Document, cited-page and passage Arabic tags agree on {ar['document_page_tag_agree']:,}. "
        "Selection supplies asset language to page context and chunking inherits the first unit's page language. "
        "Agreement is therefore weak evidence of actual script. Check mixed-language fragments before rerouting.", "",
        "| Signal | Research | Held |", "|---|---:|---:|"])
    for key in ("corruption", "presentation_forms", "bidi_controls", "script_mismatch", "latin_dominant",
                "digits", "number_anomaly", "reading_order", "order_or_layer", "ocr"):
        lines.append(f"| {key} | {ar['research']['warnings'][key]} | {held['warnings'][key]} |")
    lines.extend(["", "Held reasons (overlapping): " + ", ".join(f"{k} {v}" for k, v in held["reasons"].most_common()) + ".",
        "Warnings use script counts, replacement/control and mojibake markers, adjacent mixed digits, repeated "
        "decimal separators and page diagnostics. These are heuristics. Zero warnings cannot rule out "
        "reversed order or wrong numbers. The JSON includes exact reason combinations and source × engine × "
        "layout × decision counts, plus Arabic-dominant passages with other tags.", "",
        "## Evaluation isolation and duplicates", "",
        f"All 66 records from {leaks['sources']} assets include both pilot and test. Of core research, "
        f"{counts['asset']:,} share an asset and {match['source_union']:,} share an asset or source family. "
        "The union uses logical identity, document and translation links, identity keys and same-publisher "
        "title matches including editions and year/version-stripped stems of at least 15 characters. "
        "Title matching is a conservative hold. Missing metadata and translated titles may hide other links.", "",
        "Overlapping core counts: " + ", ".join(f"{k} {counts[k]}" for k in
        ("logical", "edition", "family", "page", "chunk", "span", "exact", "normalized", "near")) + ". "
        f"Near-only holds: {match['near_only']}. Span overlap requires the same asset and physical page "
        "with intersecting half-open source offsets.", "",
        "Exact comparison uses unchanged text. Normalization folds case and collapses whitespace. "
        "For at least ten words, compare sets of NFKC case-folded five-word shingles with 64-bit BLAKE2b "
        "keys. An inverted index over the first floor(n/5)+1 sorted keys and length filtering precede "
        "Jaccard ≥ 0.80 verification. This detects lexical reuse, not translations or paraphrases. "
        "Core deduplication prefers fewer failed screens then chunk ID. "
        f"Redundant normalized copies: {m['duplicate_types']['normalized']}. Further near matches: "
        f"{m['duplicate_types']['near']}. JSON evidence indexes are zero-based frozen row positions.", "",
        "## Recovery priorities", "",
        f"Screening pool: {opp['eligible_for_triage']:,} core review passages with valid citations and no "
        "evaluation match. Counts are overlapping upper bounds for inspection, not expected recoveries. "
        "Each group permits only the reasons listed in extraction_opportunities.json.", ""])
    for i, (key, action) in enumerate([
        ("arabic_ocr_only", "Prioritize source comparisons for Arabic OCR-only holds given the small research pool"),
        ("language_and_order", "Inspect script allocation and order before new OCR"),
        ("numeric_source_check", "Sample critical numbers against originals, preserving legitimate dose holds"),
        ("visual_structure", "Validate a small table and figure sample before expanding grid work")], 1):
        g = groups[key]
        lines.append(f"{i}. {action}. Screen {g['upper_bound']:,} passages across {g['assets']} assets "
                     f"({g['arabic']} Arabic). Effort {g['effort']}.")
    lines.extend(["", "### DZ-NLME-AR.pdf", "",
        f"The 24-page source is tagged {nlme['language']} with Arabic and French content metadata. "
        "The private opportunity file contains its SHA, page-level candidate keys, review codes, table boxes, "
        "grid dimensions and passage counts.", "",
        "| Physical page | Engine | Language | Table regions | Grid candidates | Proposed cells | Passages |",
        "|---:|---|---|---:|---:|---:|---:|"])
    for n in (4, 6, 15):
        p = nlme["pages"][n]
        lines.append(f"| {n} | {p['engine']} | {p['language']} | {len(p['table_boxes'])} | "
                     f"{len(p['grids'])} | {sum(g['cells'] for g in p['grids'])} | {sum(p['passages'].values())} |")
    lines.extend(["", "All three pages have suspect layers, unverified order, critical-token and Arabic candidate "
        "disagreements, unresolved table relationships and possible continuation. Obtain original pages and "
        "annotate column boundaries, RTL order and critical cells before testing the form-specific grid adapter. "
        "The project contains benchmark code and review guidance. No matching original, raster-grid output, "
        "cell annotations or independent OCR intermediates were located in the inspected project directories. "
        "These pages are outside passage-based recovery estimates.", "",
        "## Reproduction", "",
        "Run `python -B -m scripts.audit_training_readiness` from the repository. The manifest records input "
        "digests, code fingerprints and output digests. Metrics use one count per passage per signal unless "
        "labeled page, asset, span or review counts. Multi-page engines and layouts are combined. Topic labels "
        "combine specialty, topics and target categories and may overlap. Length percentiles use nearest ranks. "
        "Keep all identifiers and evaluation links private. No model, OCR, database or network is required."])
    return "\n".join(lines) + "\n"


def main():
    os.umask(0o077)
    records, m, leaks, opp = run()
    markdown = report(m, leaks, opp)
    now = datetime.now(timezone.utc)
    out = ROOT/"stage-a"/now.strftime("audit-%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True, exist_ok=False)
    for name, data in (("readiness_metrics", m), ("evaluation_overlap", leaks), ("extraction_opportunities", opp)):
        (out/(name+".json")).write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+"\n")
    (out/"CORPUS_TRAINING_READINESS.md").write_text(markdown)
    with (out/"private_candidate_decisions.jsonl").open("x") as stream:
        for r in records:
            print(dump(r), file=stream)
    manifest = dict(utc=now.isoformat(), python=sys.version, command="python -B -m scripts.audit_training_readiness",
        git_head=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        inputs=dict(archive=R1, size=455210153, verified_members=32, benchmark=FROZEN, seal=SEAL),
        code={name: digest(Path(name)) for name in ("scripts/audit_training_readiness.py", "scripts/build_release.py",
              "ingestion/chunking.py", "ingestion/extraction/layout.py", "ingestion/academic_policy.py",
              "docs/ACADEMIC_ASSET_POLICY.md", "tests/test_training_readiness.py")},
        outputs={p.name: digest(p) for p in out.iterdir()}, reconciled=True)
    (out/"audit_manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    print(out)
    for key in ("decisions", "waterfall", "categories", "quality_qualified"):
        print(key, m[key])
    print("Evaluation", leaks["core_research"])


if __name__ == "__main__":
    main()
