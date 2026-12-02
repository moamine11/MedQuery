"""Conservative search keys and typed observations. Original cells are kept separately."""

from datetime import date, datetime
from decimal import Decimal
import re
import unicodedata

STATUSES = {
    "main_registry": "registered",
    "temporary_suspension": "suspended",
    "non_renewal": "non_renewed",
    "withdrawal": "withdrawn",
    "registration_activity": "unknown",
}
STRENGTH = re.compile(
    r"([0-9]+(?:[,.][0-9]+)?)\s*(mg|g|kg|mcg|[µμ]g|ng|ml|l|ui|iu|%|mmol|meq)"
    r"(?:\s*/\s*(ml|l|g|kg))?", re.IGNORECASE
)


def key(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split()) if value else None


def text_value(value):
    if isinstance(value, str):
        value = value.strip()
        return value if value and value not in {"-", "—"} else None
    if type(value) in (int, float):
        return str(value)
    return None


def identifier(cell):
    value = cell["value"]
    if cell["type"] in {"s", "inlineStr", "text"}:
        return text_value(value)
    if cell["type"] == "n" and type(value) in (int, float) and int(value) == value and value >= 0:
        if value >= 10**15:
            return None  # Excel cannot reliably represent longer numeric identifiers.
        digits = str(int(value))
        if re.fullmatch(r"0+", cell["format"]):
            return digits.zfill(len(cell["format"]))
        if cell["format"] == "General":
            return digits
    return None


def date_value(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        value = value.strip()
        formats = ((r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "%Y-%m-%d"),
                   (r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", "%d/%m/%Y"))
        for pattern, fmt in formats:
            if re.fullmatch(pattern, value):
                try:
                    return datetime.strptime(value, fmt).date()
                except ValueError:
                    return None
    return None


def strength_parts(raw):
    match = STRENGTH.fullmatch(raw or "")
    if not match:
        return None, None
    number, unit, denominator = match.groups()
    return Decimal(number.replace(",", ".")), unit if denominator is None else f"{unit}/{denominator}"


def strength_key(raw):
    value, unit = strength_parts(raw)
    if value is None:
        return key(raw)
    # The numeric key ignores trailing decimal zeros. Unit notation is never converted.
    number = format(value, "f")
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    return f"{number} {key(unit)}"
