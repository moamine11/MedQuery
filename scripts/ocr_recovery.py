"""Private OCR candidate overlay v1. Run from repo with python -B -m scripts.ocr_recovery."""
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path
import re
import stat
from tempfile import mkdtemp
from zipfile import ZipFile

from scripts import task5_pilot as pilot
from scripts.audit_training_readiness import cite, prep
from scripts.targeted_text_improvements import fold, language
from scripts.task5_pilot import require, sha, digest, rows, read, write

BASE = pilot.ROOT / "ocr-recovery"
LOCAL = Path("experiments/extraction_eval/local")
ARCHIVE = "4823d36e8bbab660f2e1137d8e68c11a235e9cf1ed38f0fa2595dad8eaa9fe6e"


def unique(records, key):
    result = {}
    for r in records:
        k = key(r)
        require(k not in result, "duplicate identity")
        result[k] = r
    return result


def page(r):
    return r["asset_sha256"], int(r["physical_page"])


def numbers(t):
    return re.findall(r"[+−-]?\d+(?:[.,٫٬/]\d+)*[%‰٪]?", t)


def strength(raw, review, fix):
    confirmed = review.get("verdict") == "typed and checked"
    if fix:
        require(confirmed and fix["confirmed_by"] == "author" and fix["field"] == "strength",
                "unconfirmed correction")
    value = fix["value"] if fix else review.get("strength") if confirmed else None
    require(not confirmed or bool(value.strip()), "empty verification")
    flags = []
    if "PG" in raw["accepted_strength"].upper():
        flags.append("accepted_pg")
    if any("PG" in raw[k].upper() for k in ("strength", "strength_second")):
        flags.append("ocr_pg")
    if not re.fullmatch(r"[0-9]{2}[A-Z][0-9]{3}", re.sub(r"\s", "", raw["code"])):
        flags.append("code_format")
    if not raw["row_number"].strip(" .|").isdigit():
        flags.append("row_number")
    return dict(verified_strength=value, full_row_verified=False, flags=flags,
                strength_source="author" if fix else "typed" if confirmed else None)


def register(load):
    gold = load("table_experiment/gold_template.csv")
    h, = {r["asset_sha256"] for r in gold}
    raw = load("claude_run/register_rows.csv")
    # Same inclusion rule as build_outputs.py, without OCR substitutions to the code.
    drugs = [r for r in raw if len(re.sub("[^0-9A-Z]", "", r["code"].upper())) == 6
             or r["row_number"].strip(" .|").isdigit()]
    for n in {r["physical_page"] for r in gold}:
        def anchors(data):
            return {(r["row_number"], r["code"]) for r in data if r["physical_page"] == n}
        require(len(anchors(gold) & anchors(drugs)) >= 10, "register page mismatch")
    reviews = defaultdict(list)
    for v in load("validation/register_review.csv"):
        if v["verdict"] == "typed and checked":
            reviews[v["id"].split("-", 1)[1]].append(v)
    fixes = unique(load("validation/corrections.csv"), lambda r: r["id"])
    scores = unique(load("claude_run/validation_register.csv"), lambda r: r["id"])
    output = []
    for r, c in zip(drugs, load("claude_run/register_clean.jsonl"), strict=True):
        n = int(r["physical_page"])
        require((n, r["code"], r["dci"], r["form"], r["status"], r["accepted_strength"] or None)
                == tuple(c[k] for k in ("physical_page", "code", "name", "form", "status", "strength")),
                "clean/raw mismatch")
        key = f"p{n}-g{r['grid_row']}"
        checks = reviews.pop(key, [])
        require(len({x["strength"] for x in checks}) <= 1, "conflicting reviews")
        v = checks[0] if checks else {}
        fix = fixes.pop(v.get("id"), None)
        fields = strength(r, v, fix)
        match = None
        if fields["verified_strength"]:
            s = scores[v["id"]]
            require(s["human"] == fields["verified_strength"] and s["accepted"] == r["accepted_strength"]
                    and s["confirmed"] == "True", "validation mismatch")
            match = s["accepted_match"]
        output.append(dict(asset=h, page=n, grid=key, raw=r, clean=c, reviews=checks, correction=fix,
                           accepted_match=match, retrieval=fields["full_row_verified"] and not fields["flags"],
                           training=False, **fields))
    require(not fixes and not reviews, "orphan verification")
    unique(output, lambda r: r["grid"])
    return output


def tag(p, prior, suggestion):
    old = p["language"]
    require(old == suggestion["original_tag"], "tag mismatch")
    derived = prior.get("language", old)
    proposed = suggestion["suggested_tag"]
    detected, reason = language(old, p["source_text"], True)
    if derived == proposed:
        return "existing", derived
    if derived == old and detected == proposed and not reason and suggestion["confidence"] == "high":
        return "apply", proposed
    return reason or "uncertain", derived


def frozen_match(text, exact, index):
    return pilot.normalized(text) in exact or next(index.search(pilot.shingles(text)), None) is not None


def run():
    os.umask(0o077)
    archive = BASE/"incoming.zip"
    require(archive.stat().st_size == 83102255 and digest(archive) == ARCHIVE, "OCR archive")
    root = BASE/"input"
    if not root.exists():
        with ZipFile(archive) as z:
            require(len(z.namelist()) == len(set(z.namelist())), "duplicate archive entry")
            for item in z.infolist():
                require(not stat.S_ISLNK(item.external_attr >> 16)
                        and (root/item.filename).resolve().is_relative_to(root), "unsafe archive path")
            z.extractall(root)
    inventory = {}
    def load(name):
        path = BASE/"input"/LOCAL/name
        with ZipFile(archive) as z:
            require(sha(z.read(str(LOCAL/name))) == digest(path), "changed input")
        with path.open(encoding="utf-8-sig", newline="") as f:
            data = list(csv.DictReader(f) if name.endswith(".csv") else map(json.loads, f))
        inventory[name] = len(data)
        return data

    reg = register(load)
    repairs = unique(load("claude_run/arabic_repairs.jsonl"), page)
    tags = unique(load("claude_run/language_tag_final.csv"), page)
    annotations = defaultdict(list)
    for r in load("annotations.jsonl"):
        annotations[page(r)].append(r)
    reviews = unique(load("validation/arabic_review.csv"), lambda r: r["id"].split("-", 1)[1])
    wanted = repairs.keys() | tags.keys() | {(r["asset"], r["page"]) for r in reg}
    decisions = pilot.AUDIT/"private_candidate_decisions.jsonl"
    require(digest(decisions) == read(pilot.AUDIT/"audit_manifest.json")["outputs"][decisions.name]
            and digest(pilot.ZIP) == read(pilot.TEXT/"metrics.json")["base_sha256"] == pilot.R1,
            "R1 baseline")
    require(digest(pilot.TASK4/"frozen.json") == pilot.FROZEN and
            digest(pilot.TASK4/"seal.json") == pilot.SEAL, "evaluation seal")
    frozen = read(pilot.TASK4/"frozen.json")["rows"]
    require(len(frozen) == 66, "frozen count")
    exact, index = set(), pilot.Similarity()
    for i, r in enumerate(frozen):
        t = r["evidence"]["text"]
        exact.add(pilot.normalized(t))
        index.add(i, pilot.shingles(t))
    prior = unique(rows(pilot.TEXT/"pages.jsonl"), lambda r: (r["asset"], r["page"]))
    overlay = unique(rows(pilot.TEXT/"passages.jsonl"), lambda r: (r["asset"], r["chunk"]))
    pool = unique(rows(pilot.HOME/"evidence.jsonl"), lambda r: (r["asset"], r["chunk"]))
    linked = defaultdict(list)
    targets = {}
    for d in rows(decisions):
        h = d["asset"]
        if d["layer"] == "core" and any((h,n) in repairs for n in d["pages"]):
            targets[h,d["chunk"]] = d
    with ZipFile(pilot.ZIP) as z:
        assets = {a["sha"]:a for layer in ("core","temporary")
                  for a in map(json.loads,z.open(layer+"/assets.jsonl")) if a.get("run")}
        require({h for h, _ in wanted} <= pilot.eligible_core(assets.values()), "OCR asset policy")
        fam = pilot.families(assets)
        protected = {fam[r["evidence"]["asset"]] for r in frozen}
        splits = Counter(r["split"] for r in pool.values())
        require(splits == {"train":172,"validation":100} and all(
            fam[h] == r["family"] and fam[h] not in protected and pilot.split(fam[h]) == r["split"]
            for (h,_),r in pool.items()), "pilot isolation")
        unique(wanted, lambda k: (k[0][:8],k[1]))
        needed = wanted | {(h,n) for (h,_),d in targets.items() for n in d["pages"]}
        pages = defaultdict(dict)
        for p in map(json.loads,z.open("core/pages.jsonl")):
            h,n = page(p)
            if (h,n) in needed:
                require(n not in pages[h], "duplicate page")
                pages[h][n] = prep(p)
        require(sum(map(len,pages.values())) == len(needed), "unmatched pages")
        prefixes = tuple(h.encode() for h in {h for h,n in repairs})
        for line in z.open("core/chunks.jsonl"):
            if not any(token in line for token in prefixes):
                continue
            c = json.loads(pilot.VECTOR.sub(b'"vector":null',line,count=1))
            h = c["asset_sha256"]
            key = h,c["chunk_id"]
            d = targets.pop(key,None)
            if not d:
                continue
            require(d["text_hash"] == c["text_hash"] and d["pages"] == c["physical_pages"]
                    and d["decision"] == c["decision"], "chunk mismatch")
            errors = sorted(cite(c,pages[h],assets[h])[0])
            patch = overlay.get(key,{})
            ref = dict(chunk=key[1], decision=d["decision"], spans=c["spans"], errors=errors,
                       original_hash=c["text_hash"], derivative_hash=patch.get("text_hash",c["text_hash"]),
                       prior_ranges=patch.get("span_ranges"), evaluation=bool(d["evaluation"]),
                       in_pool=key in pool, in_overlay=key in overlay)
            for n in d["pages"]:
                if (h,n) in repairs:
                    linked[h,n].append(ref)
        require(not targets, "missing chunks")
    languages, arabic = [], []
    for k,s in tags.items():
        h,n = k
        action, result = tag(pages[h][n],prior.get(k,{}),s)
        languages.append(dict(asset=h,page=n,suggestion=s,action=action,language=result))
    for k,r in repairs.items():
        h,n = k
        p = pages[h][n]
        src = p["source_text"]
        old = prior.get(k,{})
        previous = old.get("text",p["normalized_text"])
        require(previous == fold(p["normalized_text"])[0], "overlay mismatch")
        review = reviews.pop(f"{h[:8]}-p{n}",{})
        verdict = review.get("verdict","unreviewed")
        require(not review or r["accepted"], "review mismatch")
        t = r["text"] or ""
        if r["method"] == "glyph_fold":
            require(t.strip() == fold(src)[0].strip(), "unexpected glyph edit")
        flags = []
        if verdict != "pass":
            flags.append(verdict)
        if review.get("notes") or re.search(r"\bdow\b",t,re.I):
            flags.append("transcription_warning")
        if verdict != "pass" or review.get("order") == "true" or p["tables"] or p["figures"]:
            flags.append("check_order")
        if any(a["requires_further_review"] for a in annotations[k]):
            flags.append("annotation_hold")
        refs = linked[k]
        if fam[h] in protected or any(x["evaluation"] for x in refs) or (t and frozen_match(t,exact,index)):
            flags.append("evaluation")
        if not any(x["decision"] == "research" and not x["errors"] for x in refs):
            flags.append("no_citable_research")
        if r["method"] == "ocr":
            if numbers(src) != numbers(t):
                flags.append("numbers_changed")
            if r["unit_fixes"]:
                flags.append("unit_substitution")
            if r["latin_kept"] < 1:
                flags.append("latin_loss")
            # Replacement is page-only. Never project old offsets into a new OCR string.
            flags.append("unmapped_ocr")
        else:
            flags.append("fold_only" if r["accepted"] else "rejected")
        retrieval = r["accepted"] and verdict == "pass" and not flags
        training = retrieval and not any(x["in_pool"] for x in refs) and not numbers(t)
        arabic.append(dict(asset=h,page=n,revision=p["revision_key"],family=fam[h],
                 source_text=src,prior_text=previous,original_refs=refs,proposal=r,review=review,
                 verdict=verdict,flags=flags,retrieval=retrieval,training=training,
                 split=pilot.split(fam[h]) if training else None,
                 requires_reembedding=r["method"]=="ocr"))
    require(not reviews, "unmatched review")
    affected = {(a["asset"],x["chunk"]):x for a in arabic for x in a["original_refs"]}
    passed = [a for a in arabic if a["verdict"] == "pass" and a["proposal"]["method"] == "ocr"]
    # This pinned batch has no passed OCR page with preserved numbers. Fail closed
    # if the premise changes instead of issuing the same zero-gain result.
    require(all("numbers_changed" in a["flags"] for a in passed), "reassess OCR candidates")
    require(not any(a["retrieval"] or a["training"] for a in arabic+reg), "unexpected promotion")
    out = BASE/"candidate-v1"
    if out.exists():
        out = Path(mkdtemp(prefix="candidate-v1-",dir=BASE))
    else:
        out.mkdir()
    for name,data in (("register",reg),("arabic",arabic),("languages",languages)):
        write(out/(name+".jsonl"),data)
    def impact(batch):
        refs = {(a["asset"],x["chunk"]):x for a in batch for x in a["original_refs"]}
        return dict(pages=len(batch), passages=len(refs),
                    research=sum(x["decision"]=="research" for x in refs.values()),
                    outside_overlay=sum(not x["in_overlay"] for x in refs.values()),
                    reviews=Counter(a["verdict"] for a in batch),
                    research_pages_outside_evaluation=sum(
                        not {"evaluation","no_citable_research"}.intersection(a["flags"]) for a in batch))
    summary = dict(accepted=impact([a for a in arabic if a["proposal"]["accepted"]]),
                   ocr=impact([a for a in arabic if a["requires_reembedding"]]),
                   passed_ocr=impact(passed), all_pages=impact(arabic),
                   register_status=Counter(r["clean"]["status"] for r in reg),
                   review_events=sum(len(r["reviews"]) for r in reg),
                   distinct_strengths=sum(bool(r["verified_strength"]) for r in reg),
                   inputs=inventory,archive=ARCHIVE,r1=pilot.R1,pilot=splits,
                   affected=len(affected), pool_overlap=sum(x["in_pool"] for x in affected.values()),
                   citation_errors=sum(bool(x["errors"]) for x in affected.values()),
                   spans=sum(len(x["spans"]) for x in affected.values()),
                   new_retrieval=sum(a["retrieval"] for a in arabic+reg),
                   new_training=sum(a["training"] for a in arabic+reg),
                   tags=Counter(r["action"] for r in languages),
                   register_flags=Counter(f for r in reg for f in r["flags"]),
                   matches=Counter(str(r["accepted_match"]) for r in reg if r["verified_strength"]),
                   arabic_flags=Counter(f for r in arabic for f in r["flags"]))
    (out/"metrics.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(out)


if __name__ == "__main__":
    run()
