"""Text helpers: normalization, tokens, numbers/units, polarity, sentences."""

from __future__ import annotations

import re
import unicodedata

_TASHKEEL = re.compile("[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

STOPWORDS = {
    # fr
    "le", "la", "les", "des", "une", "un", "du", "de", "et", "ou", "en", "au", "aux", "dans", "par", "pour", "sur",
    "est", "sont", "que", "qui", "chez", "avec", "ces", "cette", "ses", "son", "sa", "il", "elle", "ils", "pas",
    # en
    "the", "and", "for", "are", "was", "were", "with", "that", "this", "from", "have", "has", "had", "been", "not",
    "can", "may", "should", "must", "will", "would", "who", "which", "than", "then", "its", "their", "such",
    # ar
    "في", "من", "على", "الى", "إلى", "عن", "ان", "أن", "ما", "هو", "هي", "ذلك", "هذا", "هذه", "التي", "الذي", "كما", "او", "أو",
}

UNIT_ALIASES = {
    "mg/kg": "mg/kg", "mg": "mg", "µg": "mcg", "μg": "mcg", "mcg": "mcg", "ug": "mcg", "g": "g", "kg": "kg",
    "ml": "ml", "ul": "ul", "iu": "iu", "ui": "iu", "%": "%", "mmhg": "mmhg", "mmol/l": "mmol/l", "mg/dl": "mg/dl",
    "an": "year", "ans": "year", "year": "year", "years": "year", "mois": "month", "month": "month", "months": "month",
    "semaine": "week", "semaines": "week", "week": "week", "weeks": "week", "jour": "day", "jours": "day", "day": "day",
    "days": "day", "heure": "hour", "heures": "hour", "hour": "hour", "hours": "hour", "h": "hour",
    "ml/min": "ml/min", "cycles": "cycle", "cycle": "cycle", "cures": "cycle", "cure": "cycle",
}
_UNIT_RE = "|".join(sorted((re.escape(u) for u in UNIT_ALIASES), key=len, reverse=True))
NUM_RE = re.compile(rf"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(?:({_UNIT_RE})(?![a-zA-Z]))?", re.IGNORECASE)

_NEGATORS = (r"\bnot\b", r"\bno\b", r"\bnever\b", r"\bwithout\b", r"\bne\b", r"\bpas\b", r"\bsans\b", r"\bnon\b",
             r"\bjamais\b", r"\baucun\w*", r"(?<![\w\u0600-\u06FF])(?:لا|غير|بدون|عدم|ليس|لن)(?![\w\u0600-\u06FF])")
_RESTRICTORS = (r"contre-?indiqu\w*", r"contraindicat\w*", r"contraindicated", r"\bavoid\w*", r"\binterdit\w*",
                r"déconseill\w*|deconseill\w*", r"\bprohibit\w*", r"يمنع", r"ممنوع", r"تجنب", r"مضاد\s+استطباب", r"موانع|مانع")
_NEG_RE = re.compile("|".join(_NEGATORS), re.IGNORECASE)
_RESTRICT_RE = re.compile("|".join(_RESTRICTORS), re.IGNORECASE)


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").casefold().translate(_AR_DIGITS)
    t = _TASHKEEL.sub("", t)
    t = t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    t = "".join(c for c in unicodedata.normalize("NFD", t) if not unicodedata.combining(c))
    return t


def stem(tok: str) -> str:
    if re.match(r"[\u0600-\u06FF]", tok):
        for p in ("وال", "بال", "لل", "ال", "و", "ب", "ل"):
            if tok.startswith(p) and len(tok) - len(p) >= 3:
                tok = tok[len(p):]
                break
        return tok[:6]
    return tok[:6] if len(tok) > 6 else tok


def content_tokens(text: str) -> list[str]:
    toks = re.findall(r"[a-z]+|[\u0600-\u06FF]+", normalize(text))
    return [stem(t) for t in toks if len(t) >= 3 and t not in STOPWORDS]


def numbers(text: str) -> list[tuple[float, str]]:
    """(value, canonical unit or "") for every number; years (1900-2100) without unit are skipped."""
    out = []
    for m in NUM_RE.finditer(normalize(text)):
        v = float(m.group(1).replace(",", "."))
        u = UNIT_ALIASES.get((m.group(2) or "").lower(), "")
        if not u and 1900 <= v <= 2100 and float(v).is_integer():
            continue
        out.append((v, u))
    return out


def polarity_restricted(text: str) -> bool:
    """True when the sentence nets out to a restriction (odd number of negation/restriction cues)."""
    t = normalize(text)
    # A negation inside a condition ("sans drapeau rouge", "en l'absence de X", "without X") scopes the
    # condition, not the main assertion, so it must not flip the polarity.
    t = re.sub(r"\bsans danger\b|\bsafe\b", " ", t)
    t = re.sub(r"(?:\bsans\b|\bwithout\b|en l'absence d[e']|in the absence of|(?<![\w\u0600-\u06FF])بدون(?![\w\u0600-\u06FF]))[^,.;:?!؟،]*", " ", t)
    t = re.sub(r"\bne\b[^.;,]{0,30}\bpas\b", " negpair ", t)  # French "ne ... pas" counts once
    t = re.sub(r"\bn'\s*\w+\s+pas\b", " negpair ", t)
    n = len(_NEG_RE.findall(t)) + len(re.findall(r"\bnegpair\b", t))
    n += len(_RESTRICT_RE.findall(t))
    return n % 2 == 1


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?؟;])\s+|\n+|[•▪●]", text or "")
    return [p.strip(" -–—\t") for p in parts if p and len(p.strip()) > 2]


CITATION_RE = re.compile(r"\[\s*([A-Za-z]*\d+(?:\s*[,;]\s*[A-Za-z]*\d+)*)\s*\]")


def extract_citation_ids(sentence: str) -> list[str]:
    ids = []
    for m in CITATION_RE.finditer(sentence):
        ids += [x.strip() for x in re.split(r"[,;]", m.group(1))]
    return ids


def strip_citations(sentence: str) -> str:
    return CITATION_RE.sub(" ", sentence).strip()


ABSTAIN_PHRASES = (
    "insufficient evidence", "not enough evidence", "cannot answer", "can't answer", "no information", "does not contain",
    "preuves insuffisantes", "informations insuffisantes", "ne permet pas de répondre", "je ne peux pas répondre",
    "pas assez d'informations", "aucune information", "ne contient pas", "ne contiennent pas",
    "لا تتوفر معلومات كافية", "لا تكفي", "لا يمكن الإجابة", "لا توجد معلومات", "المعلومات غير كافية", "لا تتضمن",
)


def looks_like_abstention(answer: str) -> bool:
    a = (answer or "").casefold()
    return any(p in a for p in ABSTAIN_PHRASES)
