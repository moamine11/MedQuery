"""Read-only corpus checks for text defects found during manual annotation.

Reads core/pages.jsonl, writes a list of flagged pages under local/ and prints
totals. The corpus is never modified.
"""

import csv
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

EXPERIMENT_DIR = Path(__file__).resolve().parent
PAGES_PATH = EXPERIMENT_DIR.parents[1] / "core" / "pages.jsonl"
OUTPUT_PATH = EXPERIMENT_DIR / "local" / "text_quality_flags.csv"

PRESENTATION_FORMS = re.compile("[\ufb50-\ufdff\ufe70-\ufefc]+")
ARABIC_LETTERS = re.compile("[\u0621-\u064a]")
LATIN_LETTERS = re.compile("[A-Za-zÀ-ÿ]")
ARABIC_WORD = re.compile("[\u0621-\u064a]{3,}")
# Latin letters that stand in for Arabic ligatures when a PDF font map is broken.
BROKEN_FONT = re.compile("[\u01fc\u01fd\u0200-\u021b](?=[\u0600-\u06ff\ufb50-\ufefc])"
                         "|(?<=[\u0600-\u06ff\ufb50-\ufefc])[\u01fc\u01fd\u0200-\u021b]")


def fold_presentation_forms(text):
    """Replace Arabic display glyphs with real letters, leaving all other text as is.

    NFKC on the whole string would also rewrite characters that matter in doses
    (for example superscripts), so it is applied only to the Arabic glyph runs.
    """
    return PRESENTATION_FORMS.sub(lambda m: unicodedata.normalize("NFKC", m.group()), text)


def is_reversed_arabic(text, min_words=10):
    """True when Arabic looks stored in visual (right-to-left flipped) order."""
    words = ARABIC_WORD.findall(fold_presentation_forms(text))
    if len(words) < min_words:
        return False
    # Ta marbuta can only end a word; the article "al" normally starts one.
    impossible = sum(word.startswith("ة") for word in words)
    article = sum(word.startswith("ال") for word in words)
    flipped = sum(word.endswith("لا") for word in words)
    return impossible / len(words) > 0.02 and flipped > article


def has_wrong_language_tag(tag, text, min_letters=200):
    arabic = len(ARABIC_LETTERS.findall(fold_presentation_forms(text)))
    total = arabic + len(LATIN_LETTERS.findall(text))
    if total < min_letters:
        return False
    share = arabic / total
    return (tag == "ar" and share < 0.10) or (tag in {"fr", "en"} and share > 0.50)


def page_flags(page):
    text = page.get("source_text") or ""
    flags = []
    if PRESENTATION_FORMS.search(text):
        flags.append("arabic_presentation_forms")
    if is_reversed_arabic(text):
        flags.append("arabic_reversed")
    if BROKEN_FONT.search(text):
        flags.append("broken_font_mapping")
    if has_wrong_language_tag(page.get("language"), text):
        flags.append("wrong_language_tag")
    return flags


def main():
    totals, eligible, rows = Counter(), Counter(), []
    with PAGES_PATH.open(encoding="utf-8") as stream:
        for line in stream:
            page = json.loads(line)
            totals["pages"] += 1
            normalized = page.get("normalized_text") or ""
            if PRESENTATION_FORMS.search(normalized):
                totals["presentation_forms_left_in_normalized_text"] += 1
            for flag in page_flags(page):
                totals[flag] += 1
                eligible[flag] += bool(page.get("retrieval_eligible"))
                rows.append((page["asset_sha256"], page["physical_page"], flag,
                             page.get("language"), page.get("status"),
                             bool(page.get("retrieval_eligible"))))
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["asset_sha256", "physical_page", "flag", "language", "status",
                         "retrieval_eligible"])
        writer.writerows(rows)
    documents = Counter(flag for _, flag in {(row[0], row[2]) for row in rows})
    for name, count in totals.items():
        print(f"{name}: {count} pages, {documents[name]} documents, "
              f"{eligible[name]} retrieval-eligible")


if __name__ == "__main__":
    main()
