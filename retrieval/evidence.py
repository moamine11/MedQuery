"""Normalize bounded R1 context passages for Qwen and verification."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any


_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_CITATION_RE = re.compile(r"^C[1-9][0-9]*$")


def prepare_generator_passages(
    context_result: Mapping[str, Any],
    decisions: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Prepare exact context-selected evidence for Amine's LocalGenerator."""

    if context_result.get("research_only") is not True:
        raise PermissionError("Only research-only context is accepted.")

    passages = context_result.get("passages") or []
    citations = context_result.get("citations") or []

    if not isinstance(passages, Sequence) or isinstance(passages, (str, bytes)):
        raise TypeError("Context passages must be a sequence.")

    if not isinstance(citations, Sequence) or isinstance(citations, (str, bytes)):
        raise TypeError("Context citations must be a sequence.")

    if not passages:
        return []

    citations_by_id: dict[str, Mapping[str, Any]] = {}

    for citation in citations:
        if not isinstance(citation, Mapping):
            raise ValueError("Malformed context citation.")

        cid = citation.get("citation_id")
        if not isinstance(cid, str) or not _CITATION_RE.fullmatch(cid):
            raise ValueError("Invalid context citation ID.")

        if cid in citations_by_id:
            raise ValueError(f"Duplicate context citation: {cid}")

        citations_by_id[cid] = citation

    prepared: list[dict[str, Any]] = []
    seen_chunks: set[str] = set()
    seen_citations: set[str] = set()

    for passage in passages:
        if not isinstance(passage, Mapping):
            raise ValueError("Malformed context passage.")

        chunk_id = passage.get("chunk_id") or passage.get("passage_id")
        if chunk_id is None:
            raise ValueError("Context passage has no chunk ID.")

        chunk_id = str(chunk_id).strip()

        if not chunk_id or chunk_id in seen_chunks:
            raise ValueError("Missing or duplicate chunk ID.")

        seen_chunks.add(chunk_id)

        decision = decisions.get(chunk_id)
        if decision is None or getattr(decision, "eligible", False) is not True:
            raise PermissionError(f"Passage {chunk_id} has no eligible decision.")

        citation_id = passage.get("context_citation_id")
        if not isinstance(citation_id, str) or not _CITATION_RE.fullmatch(citation_id):
            raise ValueError(f"Invalid citation label for passage {chunk_id}.")

        if citation_id in seen_citations:
            raise ValueError(f"Duplicate citation label: {citation_id}")

        seen_citations.add(citation_id)

        citation = citations_by_id.get(citation_id)
        if citation is None:
            raise ValueError(f"Missing source citation for {chunk_id}.")

        if str(citation.get("passage_id")) != chunk_id:
            raise ValueError(f"Citation-to-passage mismatch for {chunk_id}.")

        sha = str(passage.get("sha") or "").strip().lower()
        citation_sha = str(citation.get("sha") or "").strip().lower()

        if not _SHA_RE.fullmatch(sha):
            raise ValueError(f"Invalid source SHA-256 for {chunk_id}.")

        if citation_sha != sha:
            raise ValueError(f"Passage and citation SHA mismatch for {chunk_id}.")

        # Critical: use the fitted text, never the original oversized passage.
        text = passage.get("context_text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"Missing bounded context text for {chunk_id}.")

        if passage.get("eligible", True) is not True:
            raise PermissionError(f"Passage {chunk_id} is explicitly ineligible.")

        spans = citation.get("spans") or []
        if not isinstance(spans, Sequence) or isinstance(spans, (str, bytes)) or not spans:
            raise ValueError(f"Passage {chunk_id} has no citation spans.")


        normalized_spans = []
        pages = set()
        sections = set()
        missing_section_spans = 0
        invalid_page = False

        for span in spans:
            if not isinstance(span, Mapping):
                raise ValueError("Malformed citation span.")

            span = dict(span)

            existing_sha = span.get("asset_sha256")
            if existing_sha is not None and str(existing_sha).lower() != sha:
                raise ValueError(
                    f"Citation span has a conflicting source hash: {chunk_id}."
                )

            span_sha = span.get("sha")
            if span_sha is not None and str(span_sha).lower() != sha:
                raise ValueError(f"Citation span SHA mismatch: {chunk_id}.")

            span["asset_sha256"] = sha
            normalized_spans.append(span)

            raw_page = span.get("physical_page")

            if isinstance(raw_page, bool):
                invalid_page = True
            elif isinstance(raw_page, int) and raw_page > 0:
                pages.add(raw_page)
            elif (
                isinstance(raw_page, str)
                and raw_page.strip().isdigit()
                and int(raw_page.strip()) > 0
            ):
                pages.add(int(raw_page.strip()))
            else:
                invalid_page = True

            section_key = span.get("section_key")

            if isinstance(section_key, str) and section_key.strip():
                sections.add(section_key.strip())
            else:
                missing_section_spans += 1

        # Every span must resolve to exactly one physical PDF page.
        if invalid_page or len(pages) != 1:
            continue

        # Sections must agree across all spans.
        if sections:
            if len(sections) != 1 or missing_section_spans:
                continue
        else:
            # The model integration guide permits section_label as fallback.
            fallback_section = passage.get("section_label")

            if not isinstance(fallback_section, str) or not fallback_section.strip():
                continue

            sections.add(fallback_section.strip())

        # Resolve jurisdiction lists upstream. Never choose arbitrarily.
        jurisdiction = citation.get("jurisdiction")

        if isinstance(jurisdiction, (list, tuple, set)):
            jurisdiction_values = {
                str(value).strip()
                for value in jurisdiction
                if value is not None and str(value).strip()
            }

            if len(jurisdiction_values) > 1:
                continue

            jurisdiction = (
                next(iter(jurisdiction_values))
                if jurisdiction_values else None
            )

        elif isinstance(jurisdiction, str):
            jurisdiction = jurisdiction.strip() or None

        elif jurisdiction is not None:
            continue


        item = dict(passage)
        item.update({
            "chunk_id": chunk_id,
            "retrieval_text": text.strip(),
            "citation_id": citation_id,
            "asset_sha256": sha,
            "spans": normalized_spans,
            "eligible": True,
            "page": next(iter(pages)),
            "section": next(iter(sections)),
            "issuer": citation.get("publisher"),
            "jurisdiction": jurisdiction,
            "edition": citation.get("edition"),
        })

        prepared.append(item)

    if seen_citations != set(citations_by_id):
        raise ValueError("Context contains unmatched citation records.")

    return prepared
