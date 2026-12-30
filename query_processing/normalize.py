"""Conservative normalization and protected-term detection."""

from __future__ import annotations

import re
import unicodedata

from .models import Negation, ProtectedTerm


TASHKEEL_RE = re.compile(
    "["
    "\u0610-\u061A"
    "\u064B-\u065F"
    "\u0670"
    "\u06D6-\u06ED"
    "]"
)

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

# Multi-letter units and % are protected wherever they stand alone. Single-letter units
# (g, l) are protected only directly after a number, so French elisions such as the
# "l" of "l'amoxicilline" are never mistaken for litres.
_UNIT_BOUNDARY = r"(?![A-Za-zÀ-ÖØ-öø-ÿ'’])"
UNIT_PATTERN = (
    r"(?:(?<![A-Za-zÀ-ÖØ-öø-ÿ'’])(?:mg\s*/\s*kg|mg|ml|UI|uI|µg|mcg|kg|%|µl|mcL)" + _UNIT_BOUNDARY + r")"
    r"|(?:(?<=[0-9٠-٩])(?:g|l)" + _UNIT_BOUNDARY + r")"
    r"|(?:(?<=[0-9٠-٩]\s)(?:g|l)" + _UNIT_BOUNDARY + r")"
)

NUMBER_PATTERN = (
    r"(?<!\d)"
    r"(?:\d+(?:[.,]\d+)?(?:[/-]\d+(?:[.,]\d+)?)?|"
    r"[٠١٢٣٤٥٦٧٨٩]+(?:[.,٬][٠١٢٣٤٥٦٧٨٩]+)?)"
    r"(?!\d)"
)

NEGATION_WORDS = (
    "sans",
    "non",
    "ne",
    "pas",
    "aucun",
    "aucune",
    "no",
    "not",
    "without",
    "never",
    "لا",
    "عدم",
    "بدون",
)

DRUG_NAMES = {
    "amlodipine",
    "أملوديبين",
    "amoxicilline",
    "aspirine",
    "ceftriaxone",
    "enalapril",
    "ibuprofene",
    "ibuprofène",
    "insuline",
    "metformine",
    "metformin",
    "ميتفورمين",
    "paracetamol",
    "prednisone",
    "salbutamol",
}

_GENERAL_MEDICAL_WORDS = (
    {
        "hypertension",
        "hypotension",
        "diabète",
        "diabete",
        "diabetes",
        "glycémie",
        "glycemie",
        "grossesse",
        "enceinte",
        "traitement",
        "traitement",
        "dosage",
        "posologie",
        "contre-indication",
        "contre indication",
        "monitorage",
        "surveillance",
        "médicament",
        "medicament",
        "patient",
        "pregnancy",
        "pediatric",
        "paediatric",
        "pediatrics",
    }
)
# Drug names are deliberately excluded: spelling "repair" could change a drug identity.
def _lexicon_drug_terms() -> set[str]:
    """Drug names from the editable entity lexicon, so protection grows with the lexicon."""

    import json
    from pathlib import Path

    path = Path(__file__).with_name("data") / "entities.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {t.lower() for r in rows if r.get("type") == "drug" for t in r.get("terms", []) if len(t) >= 4}


DRUG_NAMES = DRUG_NAMES | _lexicon_drug_terms()

MEDICAL_LEXICON = sorted(_GENERAL_MEDICAL_WORDS - DRUG_NAMES)


def normalize_unicode(text: str) -> str:
    """Apply NFC and Arabic script normalization without touching protected spans."""

    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\u0640", "")
    normalized = TASHKEEL_RE.sub("", normalized)
    normalized = normalized.replace("\u0623", "\u0627")
    normalized = normalized.replace("\u0625", "\u0627")
    normalized = normalized.replace("\u0622", "\u0627")
    normalized = normalized.replace("\u0671", "\u0627")
    normalized = normalized.replace("\u0649", "\u064a")
    normalized = normalized.translate(ARABIC_DIGITS)
    return normalized


def cleanup_spacing(text: str) -> str:
    """Collapse whitespace and remove spaces before punctuation."""

    cleaned = re.sub(r"[ \t]+", " ", text)
    cleaned = re.sub(r"\s*\n\s*", "\n", cleaned)
    cleaned = re.sub(r" +([,.;؟،])", r"\1", cleaned)
    cleaned = re.sub(r"([,.;؟،])(?=\d)", r"\1", cleaned)
    cleaned = re.sub(r"([,؛؟،])(?!\n)(?=[A-Za-zÀ-ÖØ-öø-ÿ\u0600-\u06FF])", r"\1 ", cleaned)
    return cleaned.strip()


def find_protected_terms(text: str) -> list[ProtectedTerm]:
    """Find drug names, numbers and units in original text."""

    protected: list[ProtectedTerm] = []

    number_re = re.compile(NUMBER_PATTERN)
    unit_re = re.compile(UNIT_PATTERN, re.IGNORECASE)

    for match in number_re.finditer(text):
        protected.append(
            ProtectedTerm(kind="number", text=match.group(0), span=match.span())
        )
    for match in unit_re.finditer(text):
        protected.append(
            ProtectedTerm(kind="unit", text=match.group(0), span=match.span())
        )

    for drug in sorted(DRUG_NAMES, key=len, reverse=True):
        for match in re.finditer(rf"(?<![\w]){re.escape(drug)}(?![\w])", text, re.IGNORECASE):
            protected.append(
                ProtectedTerm(kind="drug", text=match.group(0), span=match.span())
            )

    protected.sort(key=lambda term: term.span)
    unique: list[ProtectedTerm] = []
    seen: set[tuple[int, int, str]] = set()
    for term in protected:
        key = (term.span[0], term.span[1], term.kind)
        if key not in seen:
            seen.add(key)
            unique.append(term)
    return unique


def detect_negations(text: str) -> list[Negation]:
    """Detect negation words without changing or interpreting them."""

    negations: list[Negation] = []
    lowered = text.lower()
    for word in NEGATION_WORDS:
        pattern = rf"(?<![\w]){re.escape(word)}(?![\w])"
        for match in re.finditer(pattern, lowered):
            original = text[match.start():match.end()]
            following = text[match.end():].strip()
            scope = following.split(".")[0].split("؟")[0].split("?")[0].strip()
            negations.append(Negation(term=original, scope=scope))

    unique: list[Negation] = []
    seen_terms: set[str] = set()
    for negation in negations:
        if negation.term not in seen_terms:
            seen_terms.add(negation.term)
            unique.append(negation)
    return unique


def correct_latin_medical_words(
    text: str,
    protected_terms: list[ProtectedTerm],
) -> str:
    """Lightly correct high-confidence Latin medical spelling outside protected spans."""

    try:
        from rapidfuzz.fuzz import ratio
    except ImportError:
        from difflib import SequenceMatcher

        def ratio(left: str, right: str) -> float:
            return 100.0 * SequenceMatcher(
                None,
                left.lower(),
                right.lower(),
            ).ratio()

    spans = [
        term.span
        for term in protected_terms
        if term.kind in ("drug", "number", "unit")
    ]

    pieces: list[str] = []
    cursor = 0
    for match in re.finditer(r"[A-Za-zÀ-ÖØ-öø-ÿ]+(?:-[A-Za-zÀ-ÖØ-öø-ÿ]+)*", text):
        start, end = match.span()
        if any(start < span_end and end > span_start for span_start, span_end in spans):
            continue

        pieces.append(text[cursor:start])
        word = match.group(0)
        if len(word) < 6:  # too short for a safe fuzzy correction
            pieces.append(word)
            cursor = end
            continue
        best_word = word
        best_score = 0.0
        for candidate in MEDICAL_LEXICON:
            score = ratio(word, candidate)
            if score > best_score:
                best_score = score
                best_word = candidate

        if best_score >= 92.0 and best_word.lower() != word.lower():
            if word[:1].isupper():
                best_word = best_word[:1].upper() + best_word[1:]
            pieces.append(best_word)
        else:
            pieces.append(word)
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces)


def normalize_query(query: str) -> tuple[str, list[ProtectedTerm], list[Negation]]:
    """Normalize text while preserving all detected protected terms in the original."""

    if not isinstance(query, str):
        raise TypeError("query must be a string")

    protected = find_protected_terms(query)
    negations = detect_negations(query)

    drug_spans = [term.span for term in protected if term.kind == "drug"]
    drug_values: dict[str, str] = {}
    masked = query
    for index in range(len(drug_spans) - 1, -1, -1):
        start, end = drug_spans[index]
        placeholder = f"\uFFF0DRUG{index}\uFFF1"
        drug_values[placeholder] = masked[start:end]
        masked = masked[:start] + placeholder + masked[end:]

    normalized = normalize_unicode(masked)
    for placeholder, drug_text in drug_values.items():
        normalized = normalized.replace(placeholder, drug_text)
    normalized = cleanup_spacing(normalized)

    correction_protected = find_protected_terms(normalized)
    normalized = correct_latin_medical_words(normalized, correction_protected)
    normalized = cleanup_spacing(normalized)
    return normalized, protected, negations
