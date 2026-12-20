"""Repair defective Arabic pages and keep a replacement only when it measurably reads better.

Candidates per page: glyph-folded corpus text, glyph-folded PyMuPDF text, Tesseract OCR.
The score is the share of Arabic words found in a word list built from healthy corpus pages.
Writes ../local/claude_run/arabic_repairs.jsonl; the corpus is never modified.
"""
import argparse, json, os, re, subprocess, sys, tempfile, unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from text_quality_checks import fold_presentation_forms, page_flags  # noqa: E402

ROOT = HERE.parents[2]
OUT = HERE.parent / "local" / "claude_run"
TESSERACT = os.environ.get("TESSERACT", r"C:\Program Files\Tesseract-OCR\tesseract.exe")
ARABIC_DEFECTS = {"arabic_presentation_forms", "arabic_reversed", "broken_font_mapping"}
DIACRITICS = re.compile("[\u064b-\u065f\u0670\u0640]")
WORD = re.compile("[\u0621-\u064a]{3,}")
BROKEN = re.compile("[\u01fc\u01fd\u0200-\u021b]")


def arabic_words(text):
    # No glyph folding here: a search engine sees the stored characters, so the score must too.
    return WORD.findall(DIACRITICS.sub("", text))


def kept_share(original, candidate, pattern):
    """Share of the original's Latin words or numbers that the candidate still contains."""
    before = Counter(m.lower() for m in re.findall(pattern, unicodedata.normalize("NFKC", original)))
    after = Counter(m.lower() for m in re.findall(pattern, unicodedata.normalize("NFKC", candidate)))
    total = sum(before.values())
    return sum((before & after).values()) / total if total >= 5 else 1.0


def score(text, lexicon):
    words = arabic_words(text)
    hits = sum(word in lexicon for word in words)
    broken = len(BROKEN.findall(text))
    return (max(hits - 2 * broken, 0) / len(words) if words else 0.0), hits


def ocr(document, number, sha):
    cache = OUT / "ocr_cache" / f"{sha[:16]}_{number}.txt"
    if cache.is_file():
        return cache.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        image = os.path.join(folder, "page.png")
        document[number - 1].get_pixmap(dpi=300).save(image)
        result = subprocess.run(
            [TESSERACT, image, "stdout", "--tessdata-dir", str(OUT / "tessdata"), "-l", "ara+eng", "--psm", "3"],
            capture_output=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}, check=True)
    text = result.stdout.decode("utf-8", "replace").strip()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(text, encoding="utf-8")
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf_index", help="JSON file mapping asset SHA-256 to a local PDF path")
    args = parser.parse_args()
    pdfs = json.loads(Path(args.pdf_index).read_text(encoding="utf-8"))
    vocabulary, targets, healthy, broken = Counter(), [], [], set()
    with (ROOT / "core" / "pages.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            page = json.loads(line)
            flags = page_flags(page)
            text = page.get("source_text") or ""
            if ARABIC_DEFECTS & set(flags):
                targets.append((page["asset_sha256"], page["physical_page"], text, flags))
                if "broken_font_mapping" in flags:
                    broken.add(page["asset_sha256"])
            elif page.get("language") == "ar":
                healthy.append((page["asset_sha256"], arabic_words(text)))
    # Word list: unflagged pages of documents whose words almost all read in the right direction.
    backwards, article = Counter(), Counter()
    for sha, words in healthy:
        backwards[sha] += sum(w.startswith("ة") or w.endswith("لا") for w in words)
        article[sha] += sum(w.startswith("ال") for w in words)
    for sha, words in healthy:
        if article[sha] > 30 * backwards[sha] and sha not in broken:
            vocabulary.update(words)
    lexicon = {word for word, count in vocabulary.items() if count >= 5}
    if len(lexicon) < 500:
        sys.exit(f"word list too small ({len(lexicon)}) to score pages")
    print("lexicon", len(lexicon), "target pages", len(targets))

    def repair(target):
        sha, number, text, flags = target
        candidates = {"original": text, "glyph_fold": fold_presentation_forms(text)}
        if sha in pdfs:
            # One document handle per task: PyMuPDF handles are not thread safe.
            with pymupdf.open(pdfs[sha]) as document:
                candidates["pymupdf"] = fold_presentation_forms(document[number - 1].get_text(sort=False))
                candidates["ocr"] = ocr(document, number, sha)
        scores = {name: score(value, lexicon) for name, value in candidates.items()}
        old_share, old_hits = scores["original"]
        checks = {}
        for name, value in candidates.items():
            if name == "original":
                continue
            share, hits = scores[name]
            latin = kept_share(text, value, r"[A-Za-z]{4,}")
            numbers = kept_share(text, value, r"\d+")
            # Glyph folding changes no characters' meaning, so it only needs to gain words.
            if name == "glyph_fold":
                passed, reason = hits > old_hits, "no gain"
            elif not (share >= 0.5 and share >= old_share + 0.05 and hits >= old_hits):
                passed, reason = False, "does not read well enough"
            else:
                passed, reason = latin >= 0.8 and numbers >= 0.8, "loses drug names or numbers"
            checks[name] = (passed, reason, latin, numbers)
        passing = [n for n, c in checks.items() if c[0]]
        accept = bool(passing)
        best = max(passing or checks, key=lambda n: (round(scores[n][0], 2), scores[n][1]))
        share, hits = scores[best]
        _, reason, latin, numbers = checks[best]
        reason = "" if accept else reason
        replacement = candidates[best]
        unit_fixes = 0
        if accept and best == "ocr":
            # Frequent OCR confusion in the Arabic unit for mg, corrected only right after a number.
            replacement, unit_fixes = re.subn(r"(\d\s*)ملخ", r"\1ملغ", replacement)
        return {"asset_sha256": sha, "physical_page": number, "flags": flags, "accepted": accept,
                "method": best if accept else "none", "reason": reason, "latin_kept": round(latin, 3), "numbers_kept": round(numbers, 3), "score_before": round(old_share, 3),
                "score_after": round(share if accept else old_share, 3),
                "words_before": old_hits, "words_after": hits if accept else old_hits,
                "scores": {n: round(s[0], 3) for n, s in scores.items()},
                "unit_fixes": unit_fixes, "text": replacement if accept else ""}

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(repair, targets))
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "arabic_repairs.jsonl").open("w", encoding="utf-8") as stream:
        for row in results:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    report_rejections(results)
    print("accepted", sum(r["accepted"] for r in results), "unit fixes", sum(r["unit_fixes"] for r in results))
    for defect in sorted(ARABIC_DEFECTS):
        group = [r for r in results if defect in r["flags"]]
        fixed = [r for r in group if r["accepted"]]
        mean = lambda key: round(sum(r[key] for r in group) / len(group), 3)
        print(defect, "pages", len(group), "replaced", len(fixed), "score", mean("score_before"), "->",
              mean("score_after"), "words", sum(r["words_before"] for r in group), "->",
              sum(r["words_after"] for r in group), dict(Counter(r["method"] for r in group)))


def report_rejections(results):
    print("rejected", dict(Counter(r["reason"] for r in results if not r["accepted"])))


if __name__ == "__main__":
    main()
