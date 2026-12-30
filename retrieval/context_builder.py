"""
Build a bounded, citation-preserving context from MedQuery retrieval results.

This module does not generate medical answers and does not decide that evidence
is clinically sufficient. It prepares retrieved research passages for the
downstream LLM and preserves the identifiers/coordinates needed for verification.

R1 citation spans currently expose physical/printed page labels, section keys,
source anchors, character offsets, bounding boxes, and table-cell coordinates.
They do not expose full section headings or extracted source quotations.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any


TokenCounter = Callable[[str], int]


def _approximate_token_count(text: str) -> int:
    """
    Conservative, tokenizer-free estimate.

    This is only a fallback. Pass the actual Qwen tokenizer counter for an
    exact token budget.
    """
    return math.ceil(len(text) / 4)


def _clean_scalar(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _span_pages(spans: Any) -> list[dict[str, Any]]:
    """Normalize R1 span objects without inventing absent citation fields."""
    if not isinstance(spans, Sequence) or isinstance(spans, (str, bytes)):
        return []

    normalized: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()

    allowed = (
        "span_no",
        "physical_page",
        "printed_page_label",
        "section_key",
        "source_anchor",
        "char_start",
        "char_end",
        "bbox",
        "table_cells",
    )

    for span in spans:
        if not isinstance(span, Mapping):
            continue

        item = {key: span[key] for key in allowed if key in span}
        # A citation span needs at least a page or a source anchor to be useful.
        if item.get("physical_page") is None and not item.get("source_anchor"):
            continue

        identity = (
            item.get("span_no"),
            item.get("physical_page"),
            item.get("source_anchor"),
            item.get("char_start"),
            item.get("char_end"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        normalized.append(item)

    normalized.sort(
        key=lambda item: (
            int(item.get("physical_page") or 0),
            int(item.get("span_no") or 0),
        )
    )
    return normalized


def _source_diversity_key(passage: Mapping[str, Any]) -> str | None:
    value = passage.get("document_key")
    if value is None or not str(value).strip():
        return None
    return str(value).strip()


def _format_source_header(
    marker: str,
    passage: Mapping[str, Any],
    spans: list[dict[str, Any]],
) -> str:
    title = _clean_scalar(
        passage.get("title") or passage.get("title_as_published")
    )
    publisher = _clean_scalar(
        passage.get("publisher") or passage.get("issuer_name")
    )
    language = _clean_scalar(
        passage.get("language_tag") or passage.get("language")
    )
    evidence_role = _clean_scalar(passage.get("evidence_role"))
    currency = _clean_scalar(passage.get("currency"))
    published_on = _clean_scalar(passage.get("published_on"))
    edition = _clean_scalar(
        passage.get("edition") or passage.get("edition_label")
    )
    source_type = _clean_scalar(passage.get("source_type"))
    specialty = passage.get("specialty") or passage.get("specialties")
    jurisdiction = (
        passage.get("jurisdiction")
        or passage.get("jurisdiction_codes")
        or passage.get("geographic_scope")
    )

    fields = [f"[{marker}]"]
    if title:
        fields.append(f"Title: {title}")
    if publisher:
        fields.append(f"Issuer: {publisher}")
    if language:
        fields.append(f"Language: {language}")
    if evidence_role:
        fields.append(f"Evidence role: {evidence_role}")
    if currency:
        fields.append(f"Currency: {currency}")
    if published_on:
        fields.append(f"Publication date: {published_on}")
    if edition:
        fields.append(f"Edition: {edition}")
    if source_type:
        fields.append(f"Source type: {source_type}")
    if specialty:
        specialty_text = ", ".join(map(str, specialty)) if isinstance(
            specialty, (list, tuple, set)
        ) else str(specialty)
        fields.append(f"Specialty: {specialty_text}")
    if jurisdiction:
        jurisdiction_text = ", ".join(map(str, jurisdiction)) if isinstance(
            jurisdiction, (list, tuple, set)
        ) else str(jurisdiction)
        fields.append(f"Jurisdiction: {jurisdiction_text}")

    pages: list[str] = []
    for span in spans:
        physical = span.get("physical_page")
        printed = _clean_scalar(span.get("printed_page_label"))
        if physical is not None:
            page = f"PDF page {physical}"
            if printed:
                page += f" (printed label: {printed})"
        else:
            page = f"Source anchor: {span.get('source_anchor')}"
        if page not in pages:
            pages.append(page)

    if pages:
        fields.append("Location: " + "; ".join(pages))

    section_keys = sorted(
        {
            str(span["section_key"])
            for span in spans
            if span.get("section_key") is not None
            and str(span["section_key"]).strip()
        }
    )
    if section_keys:
        # R1 exposes stable section keys, not necessarily human-readable headings.
        fields.append("Section key: " + ", ".join(section_keys))

    return "\n".join(fields)


def _make_block(
    marker: str,
    passage: Mapping[str, Any],
    spans: list[dict[str, Any]],
    text: str,
) -> str:
    header = _format_source_header(marker, passage, spans)
    return f"{header}\nEvidence:\n{text.strip()}"


def _fit_block_to_budget(
    marker: str,
    passage: Mapping[str, Any],
    spans: list[dict[str, Any]],
    text: str,
    available_tokens: int,
    token_counter: TokenCounter,
) -> tuple[str, str, int, bool] | None:
    """Return a full/truncated block fitting the remaining budget, or None."""
    block = _make_block(marker, passage, spans, text)
    count = token_counter(block)
    if count <= available_tokens:
        return block, text.strip(), count, False

    # Try a word-boundary truncation. Keep a visible marker; never silently cut.
    words = text.split()
    if not words:
        return None

    suffix = "\n[Passage shortened to fit the context budget.]"
    low, high = 0, len(words)
    best: tuple[str, str, int, bool] | None = None

    while low <= high:
        mid = (low + high) // 2
        candidate_text = " ".join(words[:mid]).rstrip() + suffix
        candidate_block = _make_block(marker, passage, spans, candidate_text)
        candidate_count = token_counter(candidate_block)

        if candidate_count <= available_tokens:
            best = (candidate_block, candidate_text, candidate_count, True)
            low = mid + 1
        else:
            high = mid - 1

    # Do not emit a metadata-only block or a tiny fragment.
    if best is None or len(best[1].replace(suffix, "").split()) < 12:
        return None
    return best


class ContextBuilder:
    """
    Turn RetrievalPipeline.search() output into bounded LLM context + citations.

    Token accounting defaults to a documented character-based estimate. For a
    true model budget, pass a callable backed by the exact Qwen tokenizer.
    """

    def __init__(
        self,
        *,
        max_context_tokens: int = 4096,
        max_passages: int = 8,
        max_per_document: int = 3,
        token_counter: TokenCounter | None = None,
    ) -> None:
        if max_context_tokens < 1:
            raise ValueError("max_context_tokens must be >= 1")
        if max_passages < 1:
            raise ValueError("max_passages must be >= 1")
        if max_per_document < 1:
            raise ValueError("max_per_document must be >= 1")

        self.max_context_tokens = max_context_tokens
        self.max_passages = max_passages
        self.max_per_document = max_per_document
        self.token_counter = token_counter or _approximate_token_count
        self.token_count_is_approximate = token_counter is None

    def build(
        self,
        retrieval_result: Mapping[str, Any],
        *,
        max_context_tokens: int | None = None,
    ) -> dict[str, Any]:
        """
        Build context from a RetrievalPipeline result.

        Expected input:
            {
              "research_only": True,
              "evidence_status": "retrieved" | "insufficient",
              "results": [ ... passage dictionaries ... ]
            }

        No medical passage text is logged or persisted by this module.
        """
        if not isinstance(retrieval_result, Mapping):
            raise TypeError("retrieval_result must be a mapping")
        if retrieval_result.get("research_only") is not True:
            raise PermissionError(
                "ContextBuilder accepts explicitly research-only retrieval results."
            )

        budget = (
            self.max_context_tokens
            if max_context_tokens is None
            else max_context_tokens
        )
        if budget < 1:
            raise ValueError("max_context_tokens must be >= 1")

        raw_results = retrieval_result.get("results") or []
        if not isinstance(raw_results, Sequence) or isinstance(
            raw_results, (str, bytes)
        ):
            raise TypeError("retrieval_result['results'] must be a sequence")

        selected_blocks: list[str] = []
        selected_passages: list[dict[str, Any]] = []
        citations: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        document_counts: dict[str, int] = {}

        excluded_temporary = 0
        excluded_duplicate = 0
        excluded_missing_id = 0
        excluded_document_cap = 0
        excluded_missing_text = 0
        excluded_budget = 0
        truncated_count = 0
        used_tokens = 0

        for passage in raw_results:
            if len(selected_passages) >= self.max_passages:
                break
            if not isinstance(passage, Mapping):
                continue

            # Fail closed for explicitly temporary records.
            if passage.get("temporary") is True:
                excluded_temporary += 1
                continue

            passage_id = _clean_scalar(
                passage.get("chunk_id") or passage.get("id")
            )
            if passage_id is None:
                excluded_missing_id += 1
                continue
            if passage_id in seen_ids:
                excluded_duplicate += 1
                continue

            text = passage.get("retrieval_text") or passage.get("passage") or ""
            if not isinstance(text, str) or not text.strip():
                excluded_missing_text += 1
                continue

            document_key = _source_diversity_key(passage)
            if document_key is not None:
                count = document_counts.get(document_key, 0)
                if count >= self.max_per_document:
                    excluded_document_cap += 1
                    continue

            spans = _span_pages(passage.get("spans"))
            marker = f"C{len(selected_passages) + 1}"
            remaining = budget - used_tokens
            fitted = _fit_block_to_budget(
                marker,
                passage,
                spans,
                text,
                remaining,
                self.token_counter,
            )
            if fitted is None:
                excluded_budget += 1
                continue

            block, context_text, block_tokens, was_truncated = fitted
            selected_blocks.append(block)
            used_tokens += block_tokens
            seen_ids.add(passage_id)
            if document_key is not None:
                document_counts[document_key] = (
                    document_counts.get(document_key, 0) + 1
                )
            if was_truncated:
                truncated_count += 1

            passage_copy = dict(passage)
            passage_copy["context_citation_id"] = marker
            passage_copy["context_text"] = context_text
            passage_copy["context_truncated"] = was_truncated
            selected_passages.append(passage_copy)

            citations.append(
                {
                    "citation_id": marker,
                    "passage_id": passage_id,
                    "digest": passage.get("digest"),
                    "sha": passage.get("sha"),
                    "document_key": passage.get("document_key"),
                    "title": passage.get("title")
                    or passage.get("title_as_published"),
                    "publisher": passage.get("publisher")
                    or passage.get("issuer_name"),
                    "language": passage.get("language_tag")
                    or passage.get("language"),
                    "evidence_role": passage.get("evidence_role"),
                    "currency": passage.get("currency"),
                    "published_on": passage.get("published_on"),
                    "edition": passage.get("edition")
                    or passage.get("edition_label"),
                    "source_type": passage.get("source_type"),
                    "specialty": passage.get("specialty")
                    or passage.get("specialties"),
                    "jurisdiction": passage.get("jurisdiction")
                    or passage.get("jurisdiction_codes")
                    or passage.get("geographic_scope"),
                    "spans": spans,
                    "has_page_locator": any(
                        span.get("physical_page") is not None for span in spans
                    ),
                    "has_section_key": any(
                        span.get("section_key") is not None for span in spans
                    ),
                }
            )

        context = "\n\n---\n\n".join(selected_blocks)
        actual_count = self.token_counter(context) if context else 0
        # Per-block accounting may include separator overhead only once here.
        if actual_count > budget:
            # Safety check: never return context above the configured budget.
            raise RuntimeError(
                "Context token accounting exceeded the configured budget; "
                "supply a consistent token_counter or reduce the budget."
            )

        if not selected_passages:
            evidence_status = "insufficient"
        else:
            evidence_status = retrieval_result.get("evidence_status") or "retrieved"

        return {
            "research_only": True,
            "evidence_status": evidence_status,
            "context": context,
            "token_count": actual_count,
            "token_count_is_approximate": self.token_count_is_approximate,
            "max_context_tokens": budget,
            "passage_count": len(selected_passages),
            "passages": selected_passages,
            "citations": citations,
            "diagnostics": {
                "input_result_count": len(raw_results),
                "excluded_temporary": excluded_temporary,
                "excluded_duplicate": excluded_duplicate,
                "excluded_missing_id": excluded_missing_id,
                "excluded_missing_text": excluded_missing_text,
                "excluded_document_cap": excluded_document_cap,
                "excluded_budget": excluded_budget,
                "truncated_passages": truncated_count,
            },
        }
