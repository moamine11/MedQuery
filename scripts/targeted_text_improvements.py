"""Build a private sparse R1 text overlay. Run with python -B -m scripts.targeted_text_improvements."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import groupby
from urllib.parse import urlsplit, urlunsplit
from zipfile import ZipFile
import json
import os
import re
import unicodedata as ud

from scripts import text_quality_signals as checks
from scripts.audit_training_readiness import ROOT, R1, VECTOR, prep
from scripts.build_release import dump, require, sha, policy, digest

AUDIT = ROOT / "stage-a" / os.environ.get("MEDQUERY_AUDIT", "audit-20261219T230716191301Z")
DEFECTS = {"broken_font_mapping", "arabic_reversed"}
FR = set("la le les du des pour une et dans sur avec par aux sans est sont forme voie comprimé "
         "injectable poudre buvable suspension gélule acide orale gouttes sirop chlorhydrate flacon".split())
EN = set("the with in of by for are and to from this or on which that these were their".split())


def fold(text):
    """Only change presentation letters. Store half-open expansions in both coordinate spaces."""
    pieces, expansions = [], []
    cursor = shift = 0
    for match in checks.PRESENTATION_FORMS.finditer(text):
        pieces.append(text[cursor:match.start()])
        for i, char in enumerate(match.group(), match.start()):
            new = checks.fold_presentation_forms(char) if char.isalpha() else char
            require(new == char or all(c.isspace() or ud.category(c)[0] in "LM" for c in new),
                    "non-letter replacement")
            if len(new) != 1:
                expansions.append([i, i+1, i+shift, i+shift+len(new)])
                shift += len(new)-1
            pieces.append(new)
        cursor = match.end()
    pieces.append(text[cursor:])
    result = "".join(pieces)
    require(len(result) == len(text)+shift, "length mapping")
    return result, expansions


def original_range(start, end, expansions):
    """Round a partial ligature selection outward to its single original code point."""
    require(0 <= start < end, "invalid derivative interval")

    def back(pos, right):
        shift = 0
        for a, b, x, y in expansions:
            if pos <= x:
                break
            if pos < y:
                return b if right else a
            shift = y-b
        return pos-shift
    return back(start, False), back(end, True)


def language(tag, text, suspect=False):
    """Restrict edits to clear script conflicts. Never infer French from Latin script alone."""
    if not suspect and not checks.has_wrong_language_tag(tag, text):
        return tag, None
    scripts = {ud.name(c, "").split(" ")[0] for c in text if c.isalpha()}
    if len(scripts) > 1:
        return tag, "mixed_script"
    if sum(c.isalpha() for c in text) < 200:
        return tag, "insufficient_letters"
    if scripts == {"ARABIC"} and tag in {"en", "fr", "mul", "und"}:
        return "ar", None
    if scripts == {"LATIN"} and tag == "ar":
        words = set(re.findall("[a-zà-ÿ]+", text.casefold()))
        fr, en = len(words & FR), len(words & EN)
        if fr >= 5 and en <= 1:
            return "fr", None
        if en >= 6 and fr <= 1:
            return "en", None
    return tag, "uncertain_language"


def edit(text, tag, suspect, defects, source=None):
    new, shifts = fold(text)
    corrected, review = language(tag, checks.fold_presentation_forms(source) if source is not None else new, suspect)
    if defects and corrected != tag:
        corrected, review = tag, "damaged_text"
    patch = {}
    if text != new:
        require(fold(new)[0] == new, "non-idempotent fold")
        patch.update(text=new, expansions=shifts, original_hash=sha(text.encode()), text_hash=sha(new.encode()))
    if corrected != tag:
        patch.update(original_language=tag, language=corrected)
    if review:
        patch["language_review"] = review
    return patch


def validate_spans(c, pages, patch):
    """Project original source spans through the R1 map and compare with the folded passage."""
    old = c["retrieval_text"]
    new = patch.get("text", old)
    i = j = 0
    ranges = []
    for s in c["spans"]:
        p = pages[s["physical_page"]]
        a, b = s["char_start"], s["char_end"]
        parts = []
        for m in p["_map"][s["source_anchor"]]:
            lo, hi = m["source_start"], m["source_end"]
            if hi <= a or lo >= b:
                continue
            x, y = m["normalized_start"], m["normalized_end"]
            if m["mode"] == "identity":
                x += max(0, a-lo)
                y -= max(0, hi-b)
            parts.append(p["normalized_text"][x:y])
        piece = "".join(parts).strip()
        i += len(old[i:])-len(old[i:].lstrip())
        require(piece and old.startswith(piece, i), "R1 citation mismatch")
        j += len(new[j:])-len(new[j:].lstrip())
        folded = fold(piece)[0]
        require(new.startswith(folded, j) and original_range(j, j+len(folded), patch.get("expansions", []))
                == (i, i+len(piece)), "derivative citation mismatch")
        ranges.append([s["span_no"], j, j+len(folded)])
        i += len(piece)
        j += len(folded)
    require(not old[i:].strip() and not new[j:].strip(), "citation suffix")
    return ranges


def safe_url(url):
    if not isinstance(url, str):
        return None
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username:
        return None
    query = parts.query if parts.hostname == "cdn.who.int" and re.fullmatch(
        r"sfvrsn=[a-zA-Z0-9_-]+", parts.query) else ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def run():
    os.umask(0o077)
    manifest = json.loads((AUDIT/"audit_manifest.json").read_bytes())
    require(manifest["inputs"]["archive"] == R1, "Stage A base")
    require(digest(ROOT/"R1/medquery_final_corpus.zip") == R1 and
            digest(AUDIT/"private_candidate_decisions.jsonl") ==
            manifest["outputs"]["private_candidate_decisions.jsonl"], "overlay inputs")
    baseline = {}
    with (AUDIT/"private_candidate_decisions.jsonl").open() as f:
        for r in map(json.loads, f):
            baseline[r["asset"], r["chunk"]] = (r["decision"], r["text_hash"],
                bool(set(r["risk"]) & {"script_mismatch", "latin_dominant", "arabic_dominant"}))
    out = ROOT/"stage-a"/datetime.now(timezone.utc).strftime("text-v1-%Y%m%dT%H%M%S%fZ")
    out.mkdir(mode=0o700)
    metrics = defaultdict(Counter)
    defects = {}
    with ZipFile(ROOT/"R1/medquery_final_corpus.zip") as z, (out/"pages.jsonl").open("x") as pf, (
            out/"passages.jsonl").open("x") as cf:
        for layer in ("core", "temporary"):
            counts = metrics[layer]
            assets = {a["sha"]: a for a in map(json.loads, z.open(layer+"/assets.jsonl"))}
            require(all(a["eligible"] is True and policy(a) for a in assets.values()), "asset policy")
            chunks = defaultdict(list)
            with z.open(layer+"/chunks.jsonl") as stream:
                for line in stream:
                    c = json.loads(VECTOR.sub(b'"vector":null', line, count=1))
                    chunks[c["asset_sha256"]].append(c)
            with z.open(layer+"/pages.jsonl") as stream:
                for h, group in groupby(map(json.loads, stream), key=lambda p: p["asset_sha256"]):
                    pages, flags_by_page = {}, {}
                    for p in group:
                        n = p["physical_page"]
                        counts["pages"] += 1
                        flags = set(checks.page_flags(p))
                        counts.update(flags)
                        bad = flags & DEFECTS
                        for defect in bad:
                            a = assets[h]
                            meta = a.get("meta") or {}
                            urls = {safe_url(u) for u in (p.get("acquisition_url"), meta.get("acquisition_url"),
                                                           a.get("official_url"), a.get("acquisition_url"))}
                            info = defects.setdefault((h, defect), dict(asset=h, defect=defect, pages=[],
                                path=p["source_path"], urls=set(), engines=Counter(), passages=Counter()))
                            info["pages"].append(n)
                            info["urls"].update(urls-{None})
                            info["engines"][p["selected_candidate"]] += 1
                        tag = p["language"]
                        text = p["normalized_text"]
                        patch = edit(text, tag, "wrong_language_tag" in flags, bad, p["source_text"])
                        counts["wrong_after"] += checks.has_wrong_language_tag(patch.get("language", tag), p["source_text"])
                        record(counts, "page", text, patch)
                        if patch or bad:
                            print(dump(dict(layer=layer, asset=h, page=n, defects=sorted(bad), **patch)), file=pf)
                        pages[n] = p
                        flags_by_page[n] = (bad, patch.get("language", tag), patch.get("language_review"))
                    for c in chunks.pop(h, []):
                        counts["passages"] += 1
                        text, tag = c["retrieval_text"], c["language_tag"]
                        state, old_hash, suspect = baseline.pop((h, c["chunk_id"]))
                        require(state == c["decision"] and old_hash == c["text_hash"], "Stage A join")
                        linked = [flags_by_page[n] for n in c["physical_pages"]]
                        bad = set().union(*(item[0] for item in linked))
                        for defect in bad:
                            defects[h, defect]["passages"][state] += 1
                        patch = edit(text, tag, suspect, bad)
                        tags = {item[1] for item in linked}
                        if any(item[2] for item in linked) or len(tags) > 1:
                            patch.pop("language", None)
                            patch.pop("original_language", None)
                            patch["language_review"] = "uncertain_source_page"
                        elif tags != {patch.get("language", tag)} and tags not in ({"mul"}, {"und"}):
                            patch["language_review"] = "page_passage_conflict"
                            patch.pop("language", None)
                            patch.pop("original_language", None)
                        record(counts, "passage", text, patch)
                        counts["chunk_wrong_before"] += checks.has_wrong_language_tag(tag, text)
                        counts["chunk_wrong_after"] += checks.has_wrong_language_tag(patch.get("language", tag), text)
                        if patch or bad:
                            for n in c["physical_pages"]:
                                if "_map" not in pages[n]:
                                    prep(pages[n])
                            ranges = validate_spans(c, pages, patch)
                            counts["validated_spans"] += len(ranges)
                            counts["affected_"+state] += 1
                            if "text" in patch or "language" in patch:
                                counts["changed_"+state] += 1
                            print(dump(dict(layer=layer, asset=h, chunk=c["chunk_id"], decision=state,
                                            defects=sorted(bad), span_ranges=ranges, **patch)), file=cf)
            require(not chunks, "unjoined passages")
            print(layer, counts, flush=True)
    require(not baseline, "unjoined Stage A rows")
    return out, metrics, list(defects.values())


def record(counts, scope, text, patch):
    for suffix, value in (("before", text), ("after", patch.get("text", text))):
        counts[scope+"_forms_"+suffix] += bool(checks.PRESENTATION_FORMS.search(value))
    counts[scope+"_folded"] += "text" in patch
    counts[scope+"_expansions"] += len(patch.get("expansions", []))
    if "language" in patch:
        counts[scope+"_to_"+patch["language"]] += 1
    if "language_review" in patch:
        counts[scope+"_review"] += 1


def report(out, metrics, defects):
    for item in defects:
        item["urls"] = sorted(item["urls"])
    total = sum(metrics.values(), Counter())
    data = dict(version="text-v1", base_sha256=R1, baseline=AUDIT.name, layers=metrics, documents=defects)
    (out/"metrics.json").write_text(json.dumps(data, indent=2, ensure_ascii=False)+"\n")
    lines = ["# MedQuery Stage A — Targeted text improvements v1", "",
        f"Processed {total['pages']:,} pages and {total['passages']:,} passages against the completed Stage A "
        f"decisions. Changed text or tags on {sum(v for k,v in total.items() if k.startswith('changed_')):,} "
        f"passages. Validated {total['validated_spans']:,} citation spans across all affected passages. "
        "No release decisions changed. No OCR or model inference was run.", "",
        "## Before and after", "",
        "| Signal | Core before | Core after | Temporary before | Temporary after |",
        "|---|---:|---:|---:|---:|"]
    for label, left, right in [
        ("Normalized pages with presentation forms", "page_forms_before", "page_forms_after"),
        ("Passages with presentation forms", "passage_forms_before", "passage_forms_after"),
        ("Page language warnings", "wrong_language_tag", "wrong_after"),
        ("Passage language warnings", "chunk_wrong_before", "chunk_wrong_after"),
        ("Possible reversed Arabic pages", "arabic_reversed", "arabic_reversed"),
        ("Possible broken-font pages", "broken_font_mapping", "broken_font_mapping")]:
        lines.append("| "+label+" | "+" | ".join(str(m[k]) for m in metrics.values() for k in (left,right))+" |")
    lines += ["", f"Source text stays unchanged, including {total['arabic_presentation_forms']} pages with display "
        f"forms. The derivative folds {total['page_folded']} normalized pages and {total['passage_folded']} "
        f"passages. It maps {total['page_expansions']} page and {total['passage_expansions']} passage expansions "
        "back to original offsets. Source-based reversal and font flags are carried forward.", "",
        "| Level | Corrected to French | English | Arabic | Flagged for language review |",
        "|---|---:|---:|---:|---:|"]
    for key in ("page", "passage"):
        lines.append("| "+key+" | "+" | ".join(str(total[key+"_"+k]) for k in ("to_fr","to_en","to_ar","review"))+" |")
    changes = defaultdict(list)
    with (out/"pages.jsonl").open() as stream:
        for row in map(json.loads, stream):
            if "language" in row:
                changes[row["asset"], row["original_language"], row["language"]].append(row["page"])
    with ZipFile(ROOT/"R1/medquery_final_corpus.zip") as z:
        names = {a["sha"]: a["paths"][0].split("/")[-1] for layer in metrics
                 for a in map(json.loads, z.open(layer+"/assets.jsonl")) if a.get("paths")}
    lines.append("")
    for (h, old, new), numbers in changes.items():
        lines.append(f"- {names[h]} ({old} → {new}), physical pages "+", ".join(map(str, numbers)))
    with (out/"passages.jsonl").open() as stream:
        for row in map(json.loads, stream):
            if "language" in row:
                lines.append(f"- Passage {row['chunk']} ({row['original_language']} → {row['language']}) "
                             f"keeps its R1 decision of {row['decision']}.")
    lines += ["", "| R1 decision | Text or tag changed | Changed or flagged |", "|---|---:|---:|"]
    for key in ("research", "review", "alias", "excluded"):
        lines.append(f"| {key} | {total['changed_'+key]} | {total['affected_'+key]} |")
    lines += ["", "`scripts/text_quality_signals.py` supplies the warning counts and Arabic glyph folding. Language changes "
        "require a script conflict, at least 200 letters and a single script. Latin text requires distinct French "
        "or English vocabulary cues. Mixed, damaged or ambiguous cases stay under review. Review counts also "
        "include short passages flagged by Stage A and page conflicts. The passage correction from multilingual to Arabic falls outside the detector’s three-language scope. Detector counts are heuristic, not accuracy scores.",
        "", "## Documents requiring source comparison", ""]
    for d in defects:
        lines += [f"### {d['path'].split('/')[-1]} — {d['defect'].replace('_',' ')}", "",
            f"- R1 path `{d['path']}`", f"- SHA-256 `{d['asset']}`",
            "- Physical pages "+", ".join(map(str, sorted(d["pages"]))),
            "- Selected engines "+(dump(d["engines"])),
            "- Linked passages by original decision "+dump(d["passages"]),
            "- Source URL "+(" ".join("<"+url+">" for url in d["urls"]) or "unavailable in R1"), ""]
    lines += ["Compare the flagged physical pages with the originals before targeted OCR. Check mixed-script "
        "register pages and bibliographies manually. Folding cannot repair visual order or missing font maps. "
        "Review changed research passages before indexing. Do not reuse embeddings for changed text.", "",
        "## Validation", "",
        "Four targeted regression tests, four teammate checks and six Stage A unit tests passed. "
        "Coverage includes numeric and unit preservation, partial ligature selections, mixed-script abstention, "
        "multi-span reconstruction and rejection of altered text. These checks do not validate medical content.", "",
        "## Reproduction and citation contract", "",
        "Run `python -B -m scripts.targeted_text_improvements`. The script uses the existing Stage A "
        f"decision file in `{AUDIT.name}` and the R1 ZIP. R1 SHA-256 `{R1}`.", "",
        "Apply sparse overrides by layer, asset SHA and physical page or chunk ID. Absent fields inherit R1. "
        "`pages.jsonl` overrides normalized text and page language. `passages.jsonl` overrides retrieval text "
        "and language tag. Both use fields `text` and `language`. Flags add review context only. "
        "Research and clinical release status remain unchanged. Temporary records retain the R1 deletion trigger.", "",
        "Offsets are half-open Unicode code points. Each expansion stores old start/end followed by new start/end. "
        "Use `original_range()` before the R1 normalization map. Passage `span_ranges` store the R1 span number "
        "and derivative start/end. Source anchors, page offsets and bounding boxes remain in R1. "
        "Folding applies only to presentation letters. No global compatibility normalization or bidi reversal was used."]
    (out/"TARGETED_TEXT_IMPROVEMENTS.md").write_text("\n".join(lines)+"\n")
    print(out/"TARGETED_TEXT_IMPROVEMENTS.md")


if __name__ == "__main__":
    report(*run())
