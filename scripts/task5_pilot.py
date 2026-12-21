"""Offline Task 5 review pool and draft packaging. No training or generation services."""
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile
import json
import os
import re
import sys

from scripts.audit_training_readiness import (FROZEN, SEAL, R1, ROOT, VECTOR, Similarity,
                                              normalized, shingles, source_keys)
from scripts.targeted_text_improvements import AUDIT
from scripts.build_release import sha, dump, policy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"experiments/llm"))
from common import ZIP, ROOT as TASK4, read, save, digest, require
from runtime import prompt

HOME = ROOT/"task5"
TEXT = ROOT/"stage-a"/os.environ.get("MEDQUERY_OVERLAY", "text-v1-20261220T030511356743Z")
SEED = "medquery-410"
REFERENCE = re.compile(r"\[\s*\d+(?:\s*[,;–-]\s*\d+)*\s*\]|\((?:[A-ZÀ-Ö][\w’-]+(?: et al\.)?,?\s+)(?:19|20)\d\d[a-z]?\)")
NUMBERING = re.compile(r"(?im)\b(?:chapter|section|chapitre|annexe|appendix|page)\s+\d+(?:\.\d+)*\b")
CLINICAL = re.compile(r"(?i)\d\s*(?:%|‰|mg|µg|ml|mm|cm|kg|g\b|years?|ans?\b|days?|jours?|hours?|heures?|weeks?|semaines?|mois|months?|bpm|mmhg)|[<>≤≥±]\s*\d|\d[.,]\d|\d\s*/\s*\d")


WORD_NUMBER = re.compile(
    r"\b(?:deux|trois|quatre|cinq|six|sept|huit|neuf|dix|vingt|cent|mille|two|three|four|five|seven|eight|nine|ten|hundred|thousand|twice|demi|half)\b"
    r"|\b(?:one|un|une)\s+(?:day|week|month|year|hour|jour|semaine|mois|an|heure|dose|mg|ml|fois)\b", re.I)
ARTIFACT = re.compile(
    r"\w-\s+[a-zà-ÿ]|[\ufb00-\ufb06\ufffd]|\(cid:|https?://|@|\[E\d+\]|<\\?\|"
    r"|\b(?:table|tableau|figure|annexe|appendix|bibliographie|references|acknowledgements)\b"
    r"|\b(?:confl[iﬁ]ct of interest|publisher.s note|author contributions)\b", re.I)


def number_class(text):
    # Treat citation-shaped strings as hypotheses. Nothing numerical enters the draft pool.
    rest = REFERENCE.sub(" ", text)
    stripped = NUMBERING.sub(" ", rest)
    if WORD_NUMBER.search(stripped):
        return "word_quantity_review"
    if CLINICAL.search(stripped):
        return "clinical_or_measurement"
    if any(ch.isnumeric() for ch in stripped):
        return "ambiguous_number"
    if rest != text and stripped != rest:
        return "reference_and_numbering"
    return "likely_reference" if rest != text else "likely_document_numbering"


def families(assets):
    parent = {h:h for h in assets}
    def find(x):
        while x != parent[x]:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    seen = {}
    rules = read(HOME/"family_rules.json")
    for h, a in assets.items():
        keys = source_keys(a)
        name = Path((a.get("paths") or [""])[0]).stem.casefold()
        label = re.sub(r"[\W_]+", " ", name).strip()
        keys.update(("rule",i) for i,rule in enumerate(rules) if re.search(rule,label))
        stem = re.sub(r"\b(?:ar|fr|en|english|french|arabic|français|full|manual|guide|summary|final|version|edition|v?\d+)\b", "",
                      re.sub(r"[\W_]+", " ", name))
        stem = " ".join(stem.split())
        if len(stem) >= 8:
            keys.add(("filename", stem))
        for k in keys:
            x, y = find(h), find(seen.setdefault(k, h))
            parent[max(x, y)] = min(x, y)
    return {h:find(h) for h in assets}


def split(family):
    return "validation" if int(sha((SEED+family).encode())[:8], 16) % 5 == 0 else "train"


def eligible_core(assets):
    return {a["sha"] for a in assets if a.get("run") and a["eligible"] is True
            and a.get("temporary") is False and policy(a)}


def rows(file):
    # The frozen pool stores provenance, not the full authorization nodes.
    # Resolve those from the core inventory before any downstream consumption.
    allowed = None
    if file.name == "evidence.jsonl":
        with ZipFile(ZIP) as z:
            allowed = eligible_core(map(json.loads, z.open("core/assets.jsonl")))
    with file.open() as stream:
        for row in map(json.loads, stream):
            require(allowed is None or row["asset"] in allowed, "pool asset policy")
            yield row


def write(file, records):
    with file.open("x") as stream:
        for r in records:
            print(dump(r), file=stream)


def prepare(out):
    require(digest(ZIP) == R1, "R1 archive")
    manifest = read(AUDIT/"audit_manifest.json")
    decisions = AUDIT/"private_candidate_decisions.jsonl"
    require(digest(decisions) == manifest["outputs"][decisions.name] and
            manifest["inputs"]["archive"] == read(TEXT/"metrics.json")["base_sha256"] == R1, "base")
    require(digest(TASK4/"frozen.json") == FROZEN and digest(TASK4/"seal.json") == SEAL, "evaluation")
    frozen = read(TASK4/"frozen.json")["rows"]
    require(len(frozen) == 66, "frozen cases")
    blocked = {(r["asset"],r["chunk"]) for r in rows(TEXT/"passages.jsonl")}
    bad_pages = {(r["asset"],r["page"]) for r in rows(TEXT/"pages.jsonl")}
    index = Similarity()
    exact = set()
    for i,r in enumerate(frozen):
        t = r["evidence"]["text"]
        exact.add(normalized(t))
        index.add(i, shingles(t))
    stats = Counter()
    with ZipFile(ZIP) as z:
        assets = {a["sha"]:a for layer in ("core","temporary")
                  for a in map(json.loads,z.open(layer+"/assets.jsonl")) if a.get("run")}
        allowed = eligible_core(assets.values())
        fam = families(assets)
        protected = {fam[r["evidence"]["asset"]] for r in frozen}
        targets = {}
        for r in rows(decisions):
            if r["layer"] != "core" or r["decision"] != "research":
                continue
            stats["core_research"] += 1
            h = r["asset"]
            if fam[h] in protected or r["evaluation"]:
                stats["evaluation"] += 1
            elif (r["citation"] or r["duplicates"] or not r["academic"] or r["rights"] != "internal_academic"
                  or set(r["failed"])-{"numerical"} or set(r["risk"])-{"digits"}
                  or r["page_reviews"] or r["reasons"] or r["cell_spans"]):
                stats["other_holds"] += 1
            elif (h,r["chunk"]) in blocked or any((h,n) in bad_pages for n in r["pages"]):
                stats["text_hold"] += 1
            else:
                require(r["category"] == ("targeted_verification" if r["failed"] else
                                         "candidate_for_training_review"), "category")
                targets[h,r["chunk"]] = r
        pool, queue = [], []
        for line in z.open("core/chunks.jsonl"):
            c = json.loads(VECTOR.sub(b'"vector":null', line, count=1))
            h = c["asset_sha256"]
            key = (h,c["chunk_id"])
            r = targets.pop(key,None)
            if not r:
                continue
            a = assets[h]
            t = c["retrieval_text"]
            require(h in allowed and r["text_hash"] == c["text_hash"] == sha(t.encode())
                    and c["decision"] == "research" and r["pages"] == c["physical_pages"]
                    and not c["table_id"] and c["spans"] and r["language"] == c["language_tag"], "R1 join")
            if normalized(t) in exact or next(index.search(shingles(t)),None):
                stats["extra_evaluation_match"] += 1
                continue
            row = dict(asset=h, family=fam[h], split=split(fam[h]), chunk=r["chunk"],
                       source=Path(a["paths"][0]).name, revision=c["revision_key"], role=r["role"],
                       language=r["language"], pages=r["pages"], text_hash=r["text_hash"],
                       spans=c["spans"], text=t, stored_tokens=r["tokens"], decision=r["category"])
            if ARTIFACT.search(t) or len(re.findall(r"\w+",t)) < 10 or t.count("\n") > len(t)/12:
                stats["text_screen"] += 1
                continue
            if any(ch.isnumeric() for ch in t) or WORD_NUMBER.search(t):
                queue.append(dict(row, verification=number_class(t), status="verification_required"))
            else:
                require(not r["failed"], "stage A")
                pool.append(row)
        require(not targets and stats["core_research"] == 15918, "completeness")
    # One lexical representative, even across distinct families. Short passages require exact matching.
    kept, seen, idx = [], set(), Similarity()
    for r in sorted(pool,key=lambda x:(x["asset"],x["chunk"])):
        t = normalized(r["text"])
        g = shingles(t)
        if t in seen or next(idx.search(g), None):
            stats["duplicate"] += 1
            continue
        idx.add(r["chunk"],g)
        seen.add(t)
        kept.append(r)
    require(not protected.intersection(r["family"] for r in kept+queue), "holdout")
    require(sum(v for k,v in stats.items() if k!="core_research")+len(kept)+len(queue)==15918, "pool totals")
    write(out/"evidence.jsonl", kept)
    write(out/"numbers_for_verification.jsonl", queue)
    save(out/"pool.json", dict(filters=stats, seed=SEED, protected_families=sorted(protected),
         family_rules=digest(HOME/"family_rules.json"), audit=AUDIT.name, overlay=TEXT.name, decisions=digest(decisions), overlay_digests={
          n:digest(TEXT/n) for n in ("pages.jsonl","passages.jsonl")}, archive=R1, benchmark=FROZEN,
          seal=SEAL, cases=len(frozen), evidence=digest(out/"evidence.jsonl"),
          numerical=digest(out/"numbers_for_verification.jsonl")))
    print(stats, len(kept),len(queue),Counter((r["split"],r["language"]) for r in kept))


def example(d, r):
    case = dict(language=d["question_language"], question=d["question"], evidence=r)
    system, user = prompt(case).split("\n",1)
    answer = " ".join(d["claims"]) if d["claims"] else "ABSTAIN"
    evidence = {k:r[k] for k in ("asset","family","chunk","revision","text_hash","pages","spans","source")}
    evidence["id"] = "E1"
    meta = dict(id=sha((r["chunk"]+d["question"]).encode())[:24], split=r["split"],
                question_language=case["language"], evidence_language=r["language"],
                task_type=d["task"], answerable=bool(d["claims"]), review_status="draft",
                evidence=evidence, provenance=dict(archive_sha256=R1, layer="core", audit=AUDIT.name,
                overlay_screen=TEXT.name, text_version="original", author="assistant_draft",
                template="Task4 runtime.prompt split at first newline", model_target="Qwen/Qwen3.5-9B"))
    return dict(messages=[dict(role=k,content=v) for k,v in
                          zip(("system","user","assistant"),(system,user,answer))], metadata=meta)


def validate_row(row, r, d, part):
    require(set(row)=={"messages","metadata"} and row==example(d,r), "schema or source mismatch")
    m = row["metadata"]
    e = m["evidence"]
    require(m["review_status"]=="draft" and m["split"]==part==split(r["family"]), "release or split")
    require(m["question_language"] in {"ar","fr","en"} and m["evidence_language"] in {"fr","en"},
            "language")
    require(m["task_type"] in {"condition","factual","synthesis","insufficient"}
            and m["answerable"]==(m["task_type"]!="insufficient"), "answerability")
    require(all(msg["content"].strip() for msg in row["messages"]) and d["question"].strip(), "empty")
    require(e["text_hash"]==d["text_hash"]==sha(r["text"].encode()) and e["pages"] and e["spans"]
            and set(e["pages"])=={s["physical_page"] for s in e["spans"]}
            and all(s["char_start"] < s["char_end"] and len(s["bbox"])==4 and s["source_anchor"]
                    for s in e["spans"]), "evidence linkage")
    context = row["messages"][1]["content"]
    require(context.count("[E1]")==1 and context.endswith("[E1]\n"+r["text"]), "citation context")
    answer = row["messages"][2]["content"]
    if m["answerable"]:
        require(all(c.endswith(" [E1].") and re.findall(r"\[.*?\]",c)==["[E1]"]
                    and len(c)>8 for c in d["claims"]), "claim citation")
        require(not re.search(r"\d",answer.replace("[E1]","")), "unverified numbers")
        if m["task_type"]=="synthesis":
            require(len(set(d["claims"]))>=2, "synthesis")
    else:
        require(answer=="ABSTAIN", "abstention")
    require(not any(ch.isnumeric() for ch in r["text"]) and not WORD_NUMBER.search(r["text"])
            and not ARTIFACT.search(r["text"]), "screen")


def validate(out, pool, drafts):
    info = read(out/"pool.json")
    require(info["evidence"]==digest(out/"evidence.jsonl") and info["numerical"]==
            digest(out/"numbers_for_verification.jsonl"), "file mismatch")
    require(len(drafts)<=30 and len(drafts)>0 and len(pool)==len(set(r["text_hash"] for r in pool.values())),
            "size or duplicate")
    by_family = {}
    idx, seen = Similarity(), set()
    benchmark = read(TASK4/"frozen.json")["rows"]
    questions = {normalized(r["question"]) for r in benchmark}
    for i,r in enumerate(benchmark):
        t = r["evidence"]["text"]
        seen.add(normalized(t))
        idx.add(i,shingles(t))
    for r in pool.values():
        t = r["text"]
        g = shingles(t)
        require(normalized(t) not in seen and next(idx.search(g),None) is None, "text collision")
        seen.add(normalized(t))
        idx.add(100+len(seen),g)
        family = r["family"]
        require(family not in info["protected_families"] and by_family.setdefault(family,r["split"])==
                r["split"]==split(family), "family collision")
    keys, ids = set(), set()
    examples = []
    for part in ("train","validation"):
        saved = list(rows(out/(part+".jsonl")))
        require(saved, "empty split")
        for row in saved:
            m = row["metadata"]
            k = m["evidence"]["chunk"]
            d = drafts[k]
            validate_row(row,pool[k],d,part)
            require(k not in keys and m["id"] not in ids and normalized(d["question"]) not in questions,
                    "duplicate example")
            keys.add(k)
            ids.add(m["id"])
            questions.add(normalized(d["question"]))
            examples.append(row)
    require(keys==set(drafts), "draft coverage")
    # Rejoin the small pilot to the immutable R1 source records, independent of the overlay.
    with ZipFile(ZIP) as z:
        found = set()
        for line in z.open("core/chunks.jsonl"):
            c = json.loads(VECTOR.sub(b'"vector":null',line,count=1))
            k = c["chunk_id"]
            if k in keys:
                r = pool[k]
                require(k not in found and c["decision"]=="research" and c["asset_sha256"]==r["asset"]
                        and c["spans"]==r["spans"] and c["retrieval_text"]==r["text"]
                        and c["physical_pages"]==r["pages"] and c["language_tag"]==r["language"]
                        and c["revision_key"]==r["revision"], "R1 citation join")
                found.add(k)
    require(found==keys, "missing R1 record")
    return examples


def report(out,pool,examples):
    p = list(pool.values())
    meta = [r["metadata"] for r in examples]
    info = read(out/"pool.json")
    queue = list(rows(out/"numbers_for_verification.jsonl"))
    counts = Counter(r["verification"] for r in queue)
    cross = sum(r["question_language"]!=r["evidence_language"] for r in meta)
    sizes = [sum(len(m["content"]) for m in r["messages"]) for r in examples]
    def table(group,*fields):
        return Counter(" / ".join(str(r[k]) for k in fields) for r in group)
    def measure(group):
        return f"{len(group)} passages, {len({r['asset'] for r in group})} assets, {len({r['family'] for r in group})} families"
    files = ["train.jsonl","validation.jsonl","evidence.jsonl","numbers_for_verification.jsonl",
             "pool.json","drafts.json","family_rules.json"]
    summary = dict(examples=len(meta), split_language=table(meta,"split","question_language"),
        cross_language=cross, tasks=table(meta,"task_type"), numbers=counts,
        visible_characters=sum(sizes), hashes={name:digest(out/name) for name in files},
        code=digest(Path(__file__)), task4_template=digest(Path("experiments/llm/runtime.py")),
        checks="passed",review_status="draft")
    save(out/"validation.json",summary)
    lines = ["# Task 5 — Grounded instruction pilot for Qwen/Qwen3.5-9B","",
        f"**Review only.** {len(meta)} assistant-authored drafts, {sum(r['answerable'] for r in meta)} answerable "
        f"and {sum(not r['answerable'] for r in meta)} abstentions. No draft has been approved or used for training.",
        "", "## Evidence selection", "",
        f"From 15,918 core research passages, the conservative evaluation hold removes {info['filters']['evaluation']:,}. "
        f"Stage A quality, duplicate and review signals remove {info['filters']['other_holds']:,} more. "
        f"Text overlay holds remove {info['filters'].get('text_hold',0):,} additional rows. "
        f"Formatting, extraction artifacts, short fragments and reference or visual cues remove {info['filters']['text_screen']:,}. "
        f"Another {len(queue):,} go to numerical verification. The provisional pool contains {measure(p)}.",
        "", "| Evidence language | Train pool | Validation pool | Distinct assets | Verification queue |",
        "|---|---:|---:|---:|---:|"]
    for lang in ("fr","en","ar"):
        group = [r for r in p if r["language"]==lang]
        lines.append(f"| {lang} | {sum(r['split']=='train' for r in group)} | "
                     f"{sum(r['split']=='validation' for r in group)} | {len({r['asset'] for r in group})} | "
                     f"{sum(r['language']==lang for r in queue)} |")
    lines += ["", "Task 5 uses original R1 text and spans only. All temporary material, unresolved page reviews, "
        "table or figure risk, damaged text and unreviewed overlay changes are excluded. No Arabic source passed "
        "the screen. Arabic questions use French or English evidence. The overlay is a hold list until reviewed.",
        "", "### Numerical verification", "",
        "Only otherwise eligible passages enter this queue. No queue row is in the pilot. The classifier recognizes "
        "bracketed citations and author-year references, explicitly labeled section or page numbers, word quantities, "
        "units, percentages, comparators and ratios. Uncertain numbers stay on hold. Word cues are incomplete. "
        "Verify the exact value, population, denominator, units and timing against the cited source before reuse. "
        "Reference-shaped numbers also need review. No conflicting or numerical answer was drafted.", ""]
    lines.extend(f"- {key.replace('_',' ')} — {n:,}" for key,n in sorted(counts.items()))
    lines += ["","## Pilot distribution","",
        "| Split | French | Arabic | English | Answerable | Abstain | Families |","|---|---:|---:|---:|---:|---:|---:|"]
    for part in ("train","validation"):
        g = [r for r in meta if r["split"]==part]
        ns = [sum(r["question_language"]==l for r in g) for l in ("fr","ar","en")]
        ns += [sum(r["answerable"] for r in g),sum(not r["answerable"] for r in g),
               len({r["evidence"]["family"] for r in g})]
        lines.append("| "+part+" | "+" | ".join(map(str,ns))+" |")
    lines += ["", f"{cross} cross-language cases including abstentions. "
        "Question languages are requested answer languages. An unsupported question always gets the literal "
        "Task 4 response `ABSTAIN`, irrespective of language.", ""]
    for key,n in summary["tasks"].items():
        lines.append(f"- {key} — {n}")
    lines += ["", "## JSONL contract", "",
        "One UTF-8 object per line. Only `messages` is model-visible. The first newline of the Task 4 prompt "
        "separates the system instructions from the question and E1 text. Preserve the question language, "
        "conditions and qualifications. Cite every claim. Train only on assistant tokens after approval.", "",
        "```json", json.dumps(dict(messages=[dict(role="system",content="<Task 4 grounding and language rules>"),
        dict(role="user",content="Question: <question>\n[E1]\n<verbatim evidence>"),
        dict(role="assistant",content="<claim> [E1].")],metadata=dict(id="<id>",split="train",
        question_language="fr",evidence_language="en",task_type="factual",answerable=True,review_status="draft",
        evidence=dict(id="E1",source="<filename>",asset="<sha256>",family="<component>",chunk="<id>",
        revision=None,pages=["<physical page>"],spans=["<original span object>"],text_hash="<sha256>"),
        provenance={k:"<value>" for k in meta[0]["provenance"]})),indent=2), "```", "",
        "The illustration uses placeholders. Physical pages are integers. Spans preserve source anchors, "
        "half-open character offsets and bounding boxes. Revision may be null. Metadata links the R1 digest, "
        "Stage A run, overlay screen, drafting method, target and template.", "",
        "## Validation and limitations","",
        "Passed saved-row schema, task and abstention checks, unique IDs and questions, E1 claim markers, "
        "R1 text, page, revision and full span joins. Each draft uses a different passage. "
        "The pilot deliberately samples for coverage and is too small for model selection.",
        "",
        f"The frozen benchmark and seal match Task 4. All 66 evidence records including pilots are protected. "
        f"Source links form {len(info['protected_families'])} protected components using Stage A identity, title, edition, "
        "translation and year-stripped keys plus filename aliases and conservative private family rules. "
        f"Family assignment uses seed `{SEED}` and the first eight hex digits of SHA-256(seed + component) "
        "modulo five. Zero goes to validation. The seed was chosen for pilot language coverage before training. "
        "No family crosses splits. The provisional pool has zero exact, normalized or detected near collisions "
        "internally or against frozen evidence. Near matching uses Stage A’s indexed five-word shingle Jaccard "
        "threshold of 0.80 for ten or more words. Short passages use case and whitespace normalization. "
        "Unknown translations and paraphrases may escape matching. Source grouping can overexclude. "
        "Quarantined numbers require a fresh split and collision check before admission.", "",
        "Automated checks establish linkage, not clinical correctness, semantic entailment or translation fidelity. "
        "Have bilingual reviewers confirm every claim and modality, assess abstentions and inspect source pages "
        "for missing context before approving a separate version. Keep validation sources out of training and "
        "coordinate family IDs with retrieval and evaluation owners.", "",
        "## Resources and scaling", "",
        f"Pilot messages contain {sum(sizes):,} Unicode characters ({max(sizes):,} maximum per example). "
        f"At a rough 2–4 characters per token this is {sum(sizes)//4:,}–{sum(sizes)//2:,} tokens before chat formatting. "
        "Arabic can fall outside this estimate. Check the exact tokenizer before batching. "
        f"Current pool, queue and draft inputs occupy {sum((out/n).stat().st_size for n in files)/1048576:.1f} MiB. "
        "The builder runs offline on CPU without weights. Budget one CPU and 1 GiB RAM for this scale. "
        "At 5–10 minutes per example, one review pass takes 75–150 minutes. A second independent pass doubles that.",
        "",
        "Scale only after adjudication. Sample one passage per family first, balance language and task, "
        "cache by text hash and prompt version, and generate in small local batches with an approved generator. "
        "Route cross-language and qualification checks to bilingual reviewers. Keep a separate freeze step. "
        "No weights were downloaded, no inference service was called and no fine-tuning occurred.", "",
        "## Files and reproduction","",
        "Run `python -B -m scripts.task5_pilot` from the repository with the private family rules and drafts in place. "
        "The default validates existing files. `--build` requires a fresh output directory with those inputs. "
        "The pool and verification queue are independent JSONL files. Only train.jsonl and validation.jsonl use "
        "the SFT schema. pool.json and validation.json record provenance and hashes.", "",
        "## Source counts", "", "| R1 filename | Asset prefix | Language | Split | Pool | Queue |",
        "|---|---|---|---|---:|---:|"]
    totals = Counter(r["asset"] for r in p)
    holds = Counter(r["asset"] for r in queue)
    for h,r in sorted({r["asset"]:r for r in p+queue}.items(),key=lambda pair:pair[1]["source"]):
        lines.append(f"| `{r['source']}` | {h[:12]} | {r['language']} | {r['split']} | {totals[h]} | {holds[h]} |")
    (out/"TASK5_DATASET_PILOT.md").write_text("\n".join(lines)+"\n")


def main():
    os.umask(0o077)
    out = HOME
    if sys.argv[1:]==["--build"]:
        prepare(out)
    pool = {r["chunk"]:r for r in rows(out/"evidence.jsonl")}
    labels = read(out/"drafts.json")
    drafts = {r["chunk"]:r for r in labels}
    require(len(drafts)==len(labels) and drafts.keys()<=pool.keys(), "draft references")
    if not (out/"train.jsonl").exists():
        for part in ("train","validation"):
            write(out/(part+".jsonl"),(example(d,pool[k]) for k,d in drafts.items() if pool[k]["split"]==part))
    examples = validate(out,pool,drafts)
    if not (out/"validation.json").exists():
        report(out,pool,examples)
    for name,h in read(out/"validation.json")["hashes"].items():
        require(digest(out/name)==h, "saved file drift")
    print("Validated",len(examples),"drafts",len(pool),"pool rows")


if __name__=="__main__":
    main()
