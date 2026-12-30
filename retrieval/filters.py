"""Metadata and evidence-quality filters for MedQuery retrieval."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping


def _norm(value: Any) -> str:
    """Normalize a metadata value for robust comparisons."""
    text = str(value).strip().casefold()
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _values(value: Any) -> set[str]:
    """Convert a scalar or collection metadata value to normalized strings."""
    if value is None:
        return set()
    if isinstance(value, (list, tuple, set)):
        return {_norm(item) for item in value if item is not None and str(item).strip()}
    if isinstance(value, str):
        # Country codes and labels are normally scalar. Comma-separated values
        # are also accepted for metadata imported from CSV.
        return {_norm(part) for part in value.split(",") if part.strip()}
    return {_norm(value)}


def _metadata_value(passage: Mapping[str, Any], key: str, *aliases: str, default: Any = None) -> Any:
    """Read a field from top-level corpus columns, then source_metadata."""
    metadata = passage.get("source_metadata") or {}
    if not isinstance(metadata, Mapping):
        metadata = {}
    for name in (key, *aliases):
        value = passage.get(name)
        if value is None or value == "":
            value = metadata.get(name)
        if value is not None and value != "":
            return value
    return default


_REFERENCE_TERMS = (
    "references",
    "reference list",
    "bibliography",
    "bibliographies",
    "bibliographie",
    "references bibliographiques",
    "referencias",
    "bibliografia",
    "المراجع",
    "قائمة المراجع",
    "المصادر",
    "قائمة المصادر",
)
_TOC_TERMS = (
    "table of contents",
    "contents",
    "sommaire",
    "table des matieres",
    "الفهرس",
    "المحتويات",
)


def _label_matches(value: Any, terms: tuple[str, ...]) -> bool:
    """Match a section label without matching the same word in ordinary prose."""
    label = _norm(value).strip(" \t\r\n:;,.–—-_")
    return any(label == term or label.startswith(term + " ") for term in terms)


def _leading_text_lines(value: Any, *, limit: int = 4) -> list[str]:
    """Return a few non-empty leading lines from extracted passage text."""
    if not isinstance(value, str):
        return []
    lines = []
    for raw_line in value.splitlines():
        line = raw_line.strip()
        if line:
            lines.append(line)
        if len(lines) >= limit:
            break
    return lines


def _citation_leading_lines(passage: Mapping[str, Any], *, limit: int = 5) -> list[str]:
    """Read only the first citation spans; later body mentions are not headings."""
    spans = passage.get("spans") or passage.get("citations")
    if spans is None:
        metadata = passage.get("source_metadata") or {}
        if isinstance(metadata, Mapping):
            spans = metadata.get("spans") or metadata.get("citations")
    if not isinstance(spans, (list, tuple)):
        return []
    lines: list[str] = []
    for span in spans:
        if not isinstance(span, Mapping):
            continue
        cited_text = span.get("cited_text")
        if isinstance(cited_text, str) and cited_text.strip():
            lines.extend(_leading_text_lines(cited_text, limit=limit - len(lines)))
        if len(lines) >= limit:
            break
    return lines


def _has_leading_label(passage: Mapping[str, Any], terms: tuple[str, ...]) -> bool:
    """Check metadata headings and only the beginning of text/citation content."""
    for key in ("heading", "section_label"):
        value = _metadata_value(passage, key, default="")
        if _label_matches(value, terms):
            return True

    text = _metadata_value(passage, "retrieval_text", "text", default="")
    if any(_label_matches(line, terms) for line in _leading_text_lines(text)):
        return True

    return any(
        _label_matches(line, terms)
        for line in _citation_leading_lines(passage)
    )


def is_reference_section(passage: Mapping[str, Any]) -> bool:
    """Identify bibliographies from labels or the first extracted text spans."""
    return _has_leading_label(passage, _REFERENCE_TERMS)


def is_contents_section(passage: Mapping[str, Any]) -> bool:
    """Identify tables of contents from labels or their opening text spans."""
    return _has_leading_label(passage, _TOC_TERMS)


def is_title_only_front_matter(passage: Mapping[str, Any]) -> bool:
    """Detect a title page chunk that contains only repeated document-title text.

    This is deliberately conservative: it requires missing section metadata, an
    exact occurrence of the published title in the extracted text, and very
    little non-title text after removing a bracketed translated title. A normal
    clinical passage that merely mentions the document title is retained.
    """
    if _metadata_value(passage, "heading", default="") or _metadata_value(
        passage, "section_label", default=""
    ):
        return False

    title = _metadata_value(passage, "title_as_published", "title", default="")
    text = _metadata_value(passage, "retrieval_text", "text", default="")
    if not isinstance(title, str) or not title.strip() or not isinstance(text, str):
        return False

    # Translated titles are sometimes appended in square brackets on cover pages.
    text_without_translation = re.sub(r"\[[^\]]*\]", " ", text)
    normalized_title = _norm(title)
    normalized_text = _norm(text_without_translation)
    if not normalized_title or normalized_title not in normalized_text:
        return False

    title_position = normalized_text.rfind(normalized_title)
    prefix = normalized_text[:title_position]
    suffix = normalized_text[title_position + len(normalized_title):]
    prefix = re.sub(r"[^\w]+", " ", prefix, flags=re.UNICODE).strip()
    suffix = re.sub(r"[^\w]+", " ", suffix, flags=re.UNICODE).strip()

    # On cover pages the final title is often preceded by fragmented OCR text;
    # actual passage content after a title mention should prevent exclusion.
    return len(prefix) <= 80 and len(suffix) <= 20


def is_non_evidence_section(passage: Mapping[str, Any]) -> bool:
    """Return true for references, contents, or a conservative title-only chunk."""
    return (
        is_reference_section(passage)
        or is_contents_section(passage)
        or is_title_only_front_matter(passage)
    )


@dataclass(frozen=True)
class RetrievalFilters:
    """Optional hard filters shared by lexical and dense retrieval.

    Country applicability is based on version jurisdiction metadata, never
    inferred from an issuer's country. Globally scoped sources may be included
    alongside country-specific sources when ``include_global`` is true.
    """

    languages: tuple[str, ...] = field(default_factory=tuple)
    country_codes: tuple[str, ...] = field(default_factory=tuple)
    specialties: tuple[str, ...] = field(default_factory=tuple)
    document_types: tuple[str, ...] = field(default_factory=tuple)
    authorities: tuple[str, ...] = field(default_factory=tuple)
    categories: tuple[str, ...] = field(default_factory=tuple)
    version_statuses: tuple[str, ...] = field(default_factory=tuple)
    include_global: bool = True
    exclude_educational: bool = True
    exclude_held: bool = True
    exclude_reference_sections: bool = True
    exclude_contents_sections: bool = True
    exclude_title_only_front_matter: bool = True

    def __post_init__(self) -> None:
        fields = (
            "languages", "country_codes", "specialties", "document_types",
            "authorities", "categories", "version_statuses",
        )
        for field_name in fields:
            values = getattr(self, field_name)
            cleaned = tuple(str(value).strip() for value in values if str(value).strip())
            object.__setattr__(self, field_name, cleaned)
        object.__setattr__(self, "languages", tuple(value.lower() for value in self.languages))
        object.__setattr__(self, "country_codes", tuple(value.upper() for value in self.country_codes))


def jurisdiction_relation(passage: Mapping[str, Any], preferred_country: str = "DZ") -> str:
    """Classify jurisdiction using declared version scope/country metadata."""
    countries = {
        value.upper()
        for value in _values(_metadata_value(passage, "jurisdiction_codes", "country_codes"))
    }
    scope = _norm(_metadata_value(passage, "geographic_scope", default="unknown"))
    if preferred_country.upper() in countries:
        return "applicable_country_specific"
    if scope == "global":
        return "global"
    if countries:
        return "other_country_specific"
    return "unknown"


def _is_held_or_restricted(passage: Mapping[str, Any]) -> bool:
    """Conservatively remove explicit holds/restrictions, but allow 'unknown'."""
    excluded_statuses = {"restricted", "prohibited", "held", "excluded", "rejected"}
    use_status = _norm(_metadata_value(passage, "use_status", default=""))
    if use_status in excluded_statuses:
        return True

    classification = _norm(
        _metadata_value(passage, "phase2_classification", "classification", default="")
    )
    if classification in {"held", "excluded"}:
        return True

    intake_review = _norm(_metadata_value(passage, "intake_review", default=""))
    if intake_review in {"hold", "held", "exclude", "excluded", "rejected"}:
        return True

    for flag in ("held", "is_held", "excluded", "is_excluded", "prohibited"):
        value = _metadata_value(passage, flag, default=False)
        if value is True or _norm(value) in {"true", "yes", "1"}:
            return True

    return False


def filter_passages(
    passages: Iterable[Mapping[str, Any]],
    filters: RetrievalFilters | None = None,
) -> list[dict[str, Any]]:
    """Return eligible copies of passages, applying the same rules to all methods."""
    filters = filters or RetrievalFilters()
    output: list[dict[str, Any]] = []

    for source in passages:
        item = dict(source)
        metadata = item.get("source_metadata") or {}
        if not isinstance(metadata, Mapping):
            metadata = {}

        if filters.exclude_held and _is_held_or_restricted(item):
            continue

        classification = _norm(
            _metadata_value(item, "phase2_classification", "classification", default="")
        )
        if filters.exclude_educational and classification == "educational":
            continue

        if filters.exclude_reference_sections and is_reference_section(item):
            continue
        if filters.exclude_contents_sections and is_contents_section(item):
            continue
        if filters.exclude_title_only_front_matter and is_title_only_front_matter(item):
            continue

        if filters.languages:
            actual = _norm(_metadata_value(item, "language_tag", "language", default=""))
            actual_base = actual.split("-", 1)[0]
            requested = {_norm(value) for value in filters.languages}
            if actual not in requested and actual_base not in requested:
                continue

        if filters.country_codes:
            applicable = {
                value.upper()
                for value in _values(_metadata_value(item, "jurisdiction_codes", "country_codes"))
            }
            global_scope = _norm(_metadata_value(item, "geographic_scope", default="unknown")) == "global"
            requested = {value.upper() for value in filters.country_codes}
            if not (applicable & requested or (filters.include_global and global_scope)):
                continue

        if filters.specialties:
            actual = _values(_metadata_value(item, "specialties", "specialty"))
            requested = {_norm(value) for value in filters.specialties}
            if not (actual & requested):
                continue

        if filters.document_types:
            actual = _values(_metadata_value(item, "document_type", "document_types"))
            requested = {_norm(value) for value in filters.document_types}
            if not (actual & requested):
                continue

        if filters.authorities:
            actual = _values(_metadata_value(item, "authority", "authorities"))
            requested = {_norm(value) for value in filters.authorities}
            if not (actual & requested):
                continue

        if filters.categories:
            actual = _values(_metadata_value(item, "categories", "category"))
            requested = {_norm(value) for value in filters.categories}
            if not (actual & requested):
                continue

        if filters.version_statuses:
            actual = _norm(_metadata_value(item, "version_status", "status", default=""))
            requested = {_norm(value) for value in filters.version_statuses}
            if actual not in requested:
                continue

        item["jurisdiction_relation"] = jurisdiction_relation(item)
        output.append(item)

    return output


def apply_jurisdiction_priority(
    passages: Iterable[Mapping[str, Any]],
    *,
    preferred_country: str = "DZ",
    boost: float = 0.03,
    score_field: str = "score",
) -> list[dict[str, Any]]:
    """Apply a small, explicit jurisdiction prior without modifying relevance scores."""
    if not 0.0 <= boost <= 0.20:
        raise ValueError("boost must be between 0 and 0.20")

    rows = [dict(passage) for passage in passages]
    scores = [float(passage.get(score_field, 0.0) or 0.0) for passage in rows]
    low = min(scores, default=0.0)
    high = max(scores, default=0.0)
    span = high - low

    for item, score in zip(rows, scores):
        relation = jurisdiction_relation(item, preferred_country)
        item["jurisdiction_relation"] = relation
        normalized = 1.0 if span == 0.0 else (score - low) / span
        eligible = relation == "applicable_country_specific"
        item["jurisdiction_priority_applied"] = bool(eligible and boost > 0.0)
        item["priority_score"] = normalized + (boost if eligible else 0.0)

    return sorted(
        rows,
        key=lambda item: (-float(item["priority_score"]), str(item.get("chunk_id", ""))),
    )
