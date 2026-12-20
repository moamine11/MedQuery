"""Check the suggested language-tag corrections with two independent methods.

Needs lingua-language-detector. Writes ../local/claude_run/language_tag_final.csv. Nothing is applied.
"""
import csv, json, re
from collections import Counter
from pathlib import Path

from lingua import Language, LanguageDetectorBuilder

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE.parent / "local" / "claude_run"
CODES = {Language.FRENCH: "fr", Language.ENGLISH: "en", Language.ARABIC: "ar", Language.SPANISH: "es"}
STOPWORDS = {
    "fr": set("le la les des et pour de du une dans avec par sur au aux est sont solution comprime poudre".split()),
    "en": set("the and of for with to in is are on by from that this or an as at be".split()),
}


def main():
    flagged = {(r["asset_sha256"], int(r["physical_page"]))
               for r in csv.DictReader((OUT / "language_tag_fixes.csv").open(encoding="utf-8"))}
    detector = LanguageDetectorBuilder.from_languages(*CODES).build()
    rows, corpus_wide = [], Counter()
    with (ROOT / "core" / "pages.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            page = json.loads(line)
            text = page.get("source_text") or ""
            tag, key = page.get("language"), (page["asset_sha256"], page["physical_page"])
            arabic = len(re.findall("[\u0621-\u064a]", text))
            latin = len(re.findall("[A-Za-zÀ-ÿ]", text))
            if key not in flagged and (tag not in {"fr", "en"} or latin < 400):
                continue
            # The head of a page is enough to identify the language and keeps the run short.
            sample = " ".join(re.findall("[A-Za-zÀ-ÿ']{2,}", text)[:250]).lower()
            best = detector.compute_language_confidence_values(sample)[0]
            guess, score = CODES[best.language], best.value
            if key not in flagged:
                corpus_wide["checked"] += 1
                if guess != tag and guess in {"fr", "en"} and score > 0.95:
                    corpus_wide[f"tagged {tag}, reads as {guess}"] += 1
                continue
            words = sample.split()
            counts = {lang: sum(w in vocabulary for w in words) for lang, vocabulary in STOPWORDS.items()}
            second = max(counts, key=counts.get)
            agree = second == guess and counts[second] >= 3 * min(counts.values())
            confidence = ("high" if agree and score >= 0.9 and counts[second] >= 10
                          else "medium" if second == guess and score >= 0.6 else "low")
            rows.append({
                "asset_sha256": key[0], "physical_page": key[1], "original_tag": tag, "suggested_tag": guess,
                "confidence": confidence, "detector_score": round(score, 3), "french_words": counts["fr"],
                "english_words": counts["en"], "arabic_letter_share": round(arabic / max(arabic + latin, 1), 3),
                "extraction_method": page.get("selected_candidate"), "page_status": page.get("status"),
                "human_verified": "no"})
    # Pages looked at as images. The detector reads international drug names as English.
    seen_as_french = {("5863a6ff", 15), ("5863a6ff", 22)}
    for row in rows:
        row["visual_check"] = ""
        if (row["asset_sha256"][:8], row["physical_page"]) in seen_as_french:
            row.update(suggested_tag="fr", confidence="high", visual_check="AI viewed the page: French")
    with (OUT / "language_tag_final.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), dict(Counter((r["asset_sha256"][:8], r["suggested_tag"], r["confidence"]) for r in rows)))
    print("corpus-wide fr/en tags:", dict(corpus_wide))


if __name__ == "__main__":
    main()
