"""Lightweight language detection for French, Arabic, English and mixed text."""

from __future__ import annotations

import re

from .models import Language, LanguageSegment


ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
LATIN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")
LATIN_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+")

# Markers are exclusive to one language. Words that are spelled the same in French and
# English (dose, dosage, patient, protocole, diabetes...) are deliberately absent: they
# previously made single-language questions look code-switched.
FRENCH_MARKERS = {
    "à", "au", "aux", "avec", "après", "chez", "combien", "dans", "des", "doit", "du", "est", "et",
    "faut", "femme", "grossesse", "il", "je", "la", "le", "les", "ne", "pas", "peut", "peut-on", "puis",
    "pour", "quel", "quelle", "quels", "quelles", "qu", "sans", "sont", "traitement", "un", "une",
    "enceinte", "enfant", "contre-indication", "surveillance", "suivi", "l", "d",
    "posologie", "adulte", "âgé", "âgée", "personne", "nourrisson", "insuffisance", "rénale", "diabétique",
}

ENGLISH_MARKERS = {
    "about", "after", "and", "are", "can", "does", "during", "for", "give", "how", "in", "is", "of",
    "or", "should", "the", "to", "what", "when", "which", "with", "without", "safe", "treatment",
    "pregnant", "pregnancy", "contraindication", "contraindications", "no", "not", "never",
}
# A query counts as code-switched Latin text only with at least this many exclusive hits per language.
_MIXED_MIN_HITS = 2


def _lingua_detect(text: str) -> tuple[Language | None, float]:
    """Use lingua-language-detector when available."""

    try:
        from lingua import Language as DetectedLanguage
        from lingua import LanguageDetectorBuilder
    except ImportError:
        return None, 0.0

    detector = LanguageDetectorBuilder.from_languages(
        DetectedLanguage.FRENCH,
        DetectedLanguage.ENGLISH,
        DetectedLanguage.ARABIC,
    ).build()
    detected = detector.detect_language_of(text)
    if detected is None:
        return None, 0.0

    if detected == DetectedLanguage.FRENCH:
        language: Language = "fr"
    elif detected == DetectedLanguage.ARABIC:
        language = "ar"
    elif detected == DetectedLanguage.ENGLISH:
        language = "en"
    else:
        return None, 0.0

    confidence_values = detector.compute_language_confidence_values(text)
    confidence = 0.0
    for value in confidence_values:
        if value.language == detected:
            confidence = max(0.0, min(1.0, float(value.value)))
            break
    return language, confidence


def detect_latin_language(text: str) -> tuple[Language, float]:
    """Detect French or English in a Latin-script fragment."""

    stripped = text.strip()
    if len(stripped) < 3:
        return "en", 0.35

    lowered = stripped.lower()
    french_hits = sum(
        1
        for marker in FRENCH_MARKERS
        if re.search(rf"(?<![\wÀ-ÿ]){re.escape(marker)}(?![\wÀ-ÿ])", lowered)
    )
    english_hits = sum(
        1
        for marker in ENGLISH_MARKERS
        if re.search(rf"(?<![A-Za-z]){re.escape(marker)}(?![A-Za-z])", lowered)
    )

    library_language, library_confidence = _lingua_detect(stripped)
    if library_language in ("fr", "en") and library_confidence >= 0.55:
        if (library_language == "fr" and french_hits > english_hits) or (
            library_language == "en" and english_hits >= french_hits
        ):
            return library_language, library_confidence
        if library_language == "fr" and french_hits == 0:
            library_language = "en"
        elif library_language == "en" and english_hits == 0:
            library_language = "fr"
        return library_language, max(0.55, library_confidence)

    if french_hits > english_hits:
        return "fr", min(0.95, 0.55 + 0.08 * french_hits)
    if english_hits > french_hits:
        return "en", min(0.95, 0.55 + 0.08 * english_hits)
    return "en", 0.50


def detect_language(
    text: str,
) -> tuple[Language, list[LanguageSegment], float]:
    """Return overall language, script-aware segments, and overall confidence."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if not text.strip():
        return "en", [], 0.0

    has_arabic = bool(ARABIC_RE.search(text))
    latin_words = [
        word
        for word in LATIN_WORD_RE.findall(text)
        if len(word) >= 3
        and word.lower() not in {"mg", "ml", "ui", "mcg", "kg", "mcl"}
    ]
    has_latin = bool(latin_words)

    segments: list[LanguageSegment] = []
    script_runs = re.finditer(
        r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]+"
        r"|[A-Za-zÀ-ÖØ-öø-ÿ]+(?:[’'-][A-Za-zÀ-ÖØ-öø-ÿ]+)*",
        text,
    )

    for match in script_runs:
        fragment = match.group(0)
        start, end = match.span()
        if ARABIC_RE.search(fragment):
            segment_language: Language = "ar"
            confidence = 0.95
        else:
            segment_language, confidence = detect_latin_language(fragment)

        if segments and segments[-1].language == segment_language and segments[-1].end == start:
            previous = segments[-1]
            segments[-1] = LanguageSegment(
                text=previous.text + text[previous.end:end],
                language=segment_language,
                start=previous.start,
                end=end,
                confidence=max(previous.confidence, confidence),
            )
        else:
            segments.append(
                LanguageSegment(
                    text=text[start:end],
                    language=segment_language,
                    start=start,
                    end=end,
                    confidence=confidence,
                )
            )

    if has_arabic and has_latin:
        overall: Language = "mixed"
        confidence = min(
            0.95,
            sum(segment.confidence for segment in segments) / max(1, len(segments)),
        )
    elif has_arabic:
        overall = "ar"
        confidence = 0.95 if segments else 0.50
    elif has_latin:
        lowered = text.lower()

        def _hits(markers: set[str]) -> int:
            return sum(
                1 for marker in markers
                if re.search(rf"(?<![\wÀ-ÿ]){re.escape(marker)}(?![\wÀ-ÿ])", lowered)
            )

        french_hits, english_hits = _hits(FRENCH_MARKERS), _hits(ENGLISH_MARKERS)
        if re.search(r"[éèêëàâçôûùîï]", lowered):  # accented Latin letters point to French
            french_hits += 1
        if french_hits >= _MIXED_MIN_HITS and english_hits >= _MIXED_MIN_HITS:
            overall = "mixed"
            confidence = 0.6
        elif french_hits != english_hits:
            overall = "fr" if french_hits > english_hits else "en"
            confidence = min(0.95, 0.55 + 0.08 * max(french_hits, english_hits))
        else:
            overall, confidence = detect_latin_language(text)
    else:
        overall = "en"
        confidence = 0.35

    return overall, segments, min(1.0, max(0.0, confidence))
