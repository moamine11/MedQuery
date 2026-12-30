from query_processing.language import detect_language
from verification.verify import _lang


FRENCH_MEDICAL = (
    "Le traitement par FLOT comprend 4 cycles "
    "pr\u00e9op\u00e9ratoires et 4 cycles "
    "postop\u00e9ratoires chez le patient op\u00e9rable."
)

ENGLISH = (
    "FLOT is given as 4 cycles before and "
    "4 cycles after surgery."
)

MIXED = (
    "The patient receives un traitement before surgery."
)


def test_french_medical_patient_is_not_misclassified():
    assert detect_language(FRENCH_MEDICAL)[0] == "fr"
    assert _lang(FRENCH_MEDICAL) == "fr"


def test_english_is_detected():
    assert detect_language(ENGLISH)[0] == "en"


def test_genuinely_mixed_text_remains_mixed():
    assert detect_language(MIXED)[0] == "mixed"
