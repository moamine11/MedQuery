"""Lightweight language detection for French, Arabic, English and mixed text."""

from __future__ import annotations

import re

from .models import Language, LanguageSegment


ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
LATIN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")
LATIN_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+")

# Use language-specific markers, avoiding shared cognates such as "patient".
FRENCH_MARKERS = {
    "\u00e0",
    "apres",
    "apr\u00e8s",
    "avant",
    "avec",
    "chez",
    "chirurgie",
    "combien",
    "comprend",
    "dans",
    "des",
    "dose",
    "du",
    "et",
    "femme",
    "grossesse",
    "la",
    "le",
    "les",
    "operable",
    "op\u00e9rable",
    "par",
    "pour",
    "quel",
    "quelle",
    "preoperatoires",
    "pr\u00e9op\u00e9ratoires",
    "postoperatoires",
    "postop\u00e9ratoires",
    "quatre",
    "recoit",
    "re\u00e7oit",
    "sans",
    "traitement",
    "un",
    "une",
}

ENGLISH_MARKERS = {
    "after",
    "and",
    "are",
    "because",
    "before",
    "contraindication",
    "contraindications",
    "dosage",
    "for",
    "from",
    "given",
    "in",
    "is",
    "must",
    "of",
    "pregnant",
    "receives",
    "should",
    "surgery",
    "the",
    "to",
    "treatment",
    "what",
    "when",
    "which",
    "where",
    "was",
    "were",
    "with",
    "without",
}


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
        has_french_marker = any(
            re.search(rf"(?<![\w]){re.escape(marker)}(?![\w])", lowered)
            for marker in FRENCH_MARKERS
        )
        has_english_marker = any(
            re.search(rf"(?<![\w]){re.escape(marker)}(?![\w])", lowered)
            for marker in ENGLISH_MARKERS
        )
        if has_french_marker and has_english_marker:
            overall = "mixed"
            latin_segments = [segment for segment in segments if segment.language in ("fr", "en")]
            confidence = (
                sum(segment.confidence for segment in latin_segments) / len(latin_segments)
                if latin_segments
                else 0.50
            )
        else:
            overall, confidence = detect_latin_language(text)
    else:
        overall = "en"
        confidence = 0.35

    return overall, segments, min(1.0, max(0.0, confidence))
