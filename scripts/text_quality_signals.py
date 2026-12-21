"""Pure text predicates reused from the extraction evaluation's text_quality_checks."""
import re
import unicodedata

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
