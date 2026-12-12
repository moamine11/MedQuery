"""Assemble portable tables and disjoint outcome summaries from validated R1 inputs."""

import json, sys, shutil, re
from collections import Counter, defaultdict
from contextlib import ExitStack
from pathlib import Path
from scripts.build_release import sha, policy, require, dump, SPEC


def classify(reasons, repeated):
    if "language_out" in reasons:
        return "excluded"
    if reasons:
        return "review"
    return "alias" if repeated else "research"


def context_flags(c):
    text = c["retrieval_text"].strip()
    heading = (c.get("heading") or "").strip()
    flags = []
    if re.fullmatch(
        r"(references|bibliographie|références|contents|table of contents|المراجع)[.:]?",
        heading,
        re.I,
    ):
        flags.append("reference_section")
    if (
        text == heading
        or len(re.findall(r"[^\W\d_]+", text)) < 2
        or re.fullmatch(r"https?://\S+", text)
    ):
        flags.append("fragment")
    return flags


def assemble(work):
    docs = json.loads((work / "inventory.json").read_text())
    out = work / "package"
    out.mkdir(exist_ok=True)
    stats = defaultdict(Counter)
    seen = set()
    texts = defaultdict(set)
    normalized = set()
    lengths = []
    tokens = []
    retained = {}
    cited = defaultdict(set)
    asset_states = defaultdict(set)
    page_states = defaultdict(set)

    def summary(label, states):
        for group in states.values():
            stats[label][
                next(
                    x
                    for x in ["research", "alias", "review", "excluded", "uncited"]
                    if x in group or x == "uncited"
                )
            ] += 1

    with ExitStack() as stack:
        handles = {}

        def emit(temp, table, x):
            path = out / ("temporary" if temp else "core") / (table + ".jsonl")
            if path not in handles:
                path.parent.mkdir(exist_ok=True)
                handles[path] = stack.enter_context(path.open("w"))
            print(dump(x), file=handles[path])

        for h, d in sorted(
            docs.items(), key=lambda pair: (pair[1].get("temporary", False), pair[0])
        ):
            require(policy(d), "policy changed")
            d["eligible"] = True
            d["release"] = "R1"
            temp = d.get("temporary", False)
            emit(temp, "assets", d)
            if "run" not in d:
                continue
            if temp:
                retained[h] = dict(paths=d["paths"], run=d["run"])
            doc = d["logical"]
            asset_states[h]
            cited[doc]
            for k in (
                "publisher",
                "source_type",
                "evidence_role",
                "specialty",
                "currency_status",
            ):
                stats[k][d.get(k) or "unknown"] += 1
            stats["dates"][
                (str(d["published_on"])[:4] if d.get("published_on") else "unknown")
            ] += 1
            stats["edition"]["present" if d.get("edition_label") else "absent"] += 1
            stats["layers"]["temporary" if temp else "core"] += 1
            pages = {}
            unsafe = set()
            with (work / (h + ".jsonl")).open() as f:
                for p in map(json.loads, f):
                    n = p["physical_page"]
                    p["visual_candidates"] = {
                        k: v for k, v in p["candidates"].items() if k.startswith("vlm_")
                    }
                    p["candidate_keys"] = list(p.pop("candidates"))
                    if any(
                        q["scope"] == "page"
                        and q["code"]
                        in ("unverified_reading_order", "suspect_text_layer")
                        for q in p["reviews"]
                    ):
                        unsafe.add(n)
                    pages[n] = p
            with (work / (h + ".chunks")).open() as f:
                for line in f:
                    c = json.loads(line)
                    t = c["text_hash"]
                    text = c["retrieval_text"]
                    lang = c["language_tag"]
                    normalized.add(sha(" ".join(text.casefold().split()).encode()))
                    texts[t].add("hpc" if d["run"].startswith("phases/") else "base")
                    lengths.append(len(text))
                    tokens.append(c["token_count"])
                    if unsafe.intersection(c["physical_pages"]):
                        c["reasons"].append("page_order_or_layer")
                    if re.search(
                        r"(?i)(?:^|/)(?:table|figure|appendix|supplement|algorithm)[ _0-9.-]",
                        d["paths"][0],
                    ):
                        c["reasons"].append("companion")
                    if not any(ch.isalpha() for ch in text):
                        c["reasons"].append("nonprose")
                    c["reasons"].extend(context_flags(c))
                    state = classify(c["reasons"], t in seen)
                    if state == "research":
                        seen.add(t)
                    c["decision"] = state
                    stats["outcome"][state] += 1
                    stats["language"][lang] += 1
                    stats["reasons"].update(c["reasons"])
                    stats[state + "_languages"][lang] += 1
                    stats[state + "_roles"][d["evidence_role"]] += 1
                    stats["spans"][state] += len(c["spans"])
                    asset_states[h].add(state)
                    cited[doc].add(state)
                    for n in c["physical_pages"]:
                        page_states[h, n].add(state)
                    emit(temp, "chunks", c)
            for n, p in pages.items():
                state = page_states[h, n]
                stats["page_status"][p["status"]] += 1
                stats["route"][p["routing"]["route"]] += 1
                stats["method"][p["selected_candidate"] or "none"] += 1
                stats["block_status"].update(b["status"] for b in p["blocks"])
                stats["reviews"].update(q["code"] for q in p["reviews"])
                stats["candidates"].update(p["candidate_keys"])
                if p["status"] == "needs_review" and "research" in state:
                    stats["mixed"]["review_pages_contributing"] += 1
                for k in ["tables", "figures"]:
                    stats["structured"][k] += len(p[k])
                for t in p["tables"]:
                    for candidate in (t.get("grid") or {}).get("candidates", []):
                        stats["structured"]["candidate_cells"] += len(
                            candidate.get("cells") or []
                        )
                if "\\u0000" in dump(p):
                    stats["mixed"]["sanitized_pages"] += 1

                    def clean(v):
                        if isinstance(v, str):
                            return v.replace(chr(0), "�")
                        if isinstance(v, dict):
                            return {k: clean(x) for k, x in v.items()}
                        if isinstance(v, list):
                            return list(map(clean, v))
                        return v

                    p = clean(p)
                emit(temp, "pages", p)
    summary("asset_outcome", asset_states)
    summary("document_outcome", cited)
    summary("page_outcome", page_states)
    stats["duplicates"].update(
        unique_exact=len(texts),
        unique_case_space=len(normalized),
        shared_exact=sum(len(v) == 2 for v in texts.values()),
    )
    for name, values in [("characters", lengths), ("tokens", tokens)]:
        values.sort()
        stats[name].update(
            min=values[0],
            median=values[len(values) // 2],
            p95=values[int(0.95 * len(values))],
            max=values[-1],
        )
    require(
        (
            len(asset_states),
            len(page_states),
            len(lengths),
            sum(stats["spans"].values()),
        )
        == (481, 21113, 40378, 293459),
        "totals",
    )
    stats["pharma"] = json.loads((work / "pharma.json").read_text())
    for name in ["sheets", "observations"]:
        shutil.copyfile(work / (name + ".jsonl"), out / "core" / (name + ".jsonl"))
    shutil.copyfile(work / "register.json", out / "temporary/retention_register.json")
    (out / "temporary/removal.json").write_text(dump(retained))
    (out / "model.json").write_text(dump(SPEC))
    (out / "statistics.json").write_text(
        json.dumps(stats, indent=2, ensure_ascii=False)
    )
    print(stats["outcome"])


if __name__ == "__main__":
    assemble(Path(sys.argv[1]))
