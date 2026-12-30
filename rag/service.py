"""Research-only RAG orchestration for MedQuery.

This module connects the existing query-processing output, RetrievalPipeline,
R1 academic-authorization bridge, Amine's LocalGenerator, and Sara's verifier.
It is dependency-injected and does not load model weights or open a database.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Callable

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
ABSTAIN = "ABSTAIN"


@dataclass(frozen=True)
class PassagePreparation:
    passage: dict[str, Any] | None
    reason: str | None = None


def _processed_query_payload(processed_query: Any) -> dict[str, Any]:
    if processed_query is None:
        raise ValueError("processed_query is required")
    if hasattr(processed_query, "to_dict"):
        payload = processed_query.to_dict()
    elif isinstance(processed_query, Mapping):
        payload = dict(processed_query)
    else:
        raise TypeError("processed_query must be a ProcessedQuery or mapping")
    if not isinstance(payload, dict):
        raise TypeError("ProcessedQuery.to_dict() must return a dictionary")
    return payload


def _one_distinct(values: Sequence[Any]) -> Any | None:
    """Return a value only when all spans supply the same non-empty value."""
    if not values:
        return None
    keys: list[str] = []
    originals: list[Any] = []
    for value in values:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, str) and not value.strip():
            return None
        keys.append(str(value).strip())
        originals.append(value)
    if len(set(keys)) != 1:
        return None
    return originals[0]



def _resolve_page(spans: Sequence[Mapping[str, Any]]) -> int | None:
    """Accept only one valid positive physical page shared by every span."""
    pages = []

    for span in spans:
        value = span.get("physical_page")

        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            page = value
        elif isinstance(value, str) and value.strip().isdigit():
            page = int(value.strip())
        else:
            return None

        if page <= 0:
            return None

        pages.append(page)

    if not pages or len(set(pages)) != 1:
        return None

    return pages[0]


def _resolve_section(
    spans: Sequence[Mapping[str, Any]],
    passage_section_label: Any = None,
) -> str | None:
    """Resolve one shared section, using passage metadata only as fallback."""

    keys = [span.get("section_key") for span in spans]

    if any(value is not None and str(value).strip() for value in keys):
        value = _one_distinct(keys)
    else:
        labels = [span.get("section_label") for span in spans]

        if any(value is not None and str(value).strip() for value in labels):
            value = _one_distinct(labels)
        else:
            value = passage_section_label

    if not isinstance(value, str) or not value.strip():
        return None

    return value.strip()




def _resolve_source_sha(passage: Mapping[str, Any]) -> str | None:
    candidates = {
        str(passage[field]).strip().lower()
        for field in ("sha", "asset_sha256", "source_sha256")
        if passage.get(field) is not None and str(passage[field]).strip()
    }
    if len(candidates) != 1:
        return None
    sha = candidates.pop()
    return sha if _SHA256_RE.fullmatch(sha) else None



def _resolve_jurisdiction(passage: Mapping[str, Any]) -> tuple[str | None, bool]:
    """Reconcile direct jurisdiction and jurisdiction codes without guessing."""

    def normalize(value):
        if value is None:
            return None, False

        if isinstance(value, str):
            return value.strip() or None, False

        if isinstance(value, (list, tuple, set)):
            values = {
                str(item).strip()
                for item in value
                if item is not None and str(item).strip()
            }
            if len(values) > 1:
                return None, True
            return (next(iter(values)) if values else None), False

        return None, True

    direct, bad_direct = normalize(passage.get("jurisdiction"))
    codes, bad_codes = normalize(passage.get("jurisdiction_codes"))

    if bad_direct or bad_codes:
        return None, True

    if direct and codes and direct != codes:
        return None, True

    return direct or codes, False



def prepare_passage_for_generator(raw: Mapping[str, Any]) -> PassagePreparation:
    """Resolve trusted generator metadata while preserving ``retrieval_text`` verbatim.

    R1's research row contains a source-level ``sha`` and spans belonging to that
    source. The source SHA is copied onto each span after checking for conflicts.
    Multi-page, multi-section, multi-jurisdiction, or incomplete provenance is
    rejected rather than collapsed to an arbitrary first value.
    """
    passage = dict(raw)
    chunk_id = passage.get("chunk_id")
    if chunk_id is None or not str(chunk_id).strip():
        return PassagePreparation(None, "missing_chunk_id")
    text = passage.get("retrieval_text")
    if not isinstance(text, str) or not text.strip():
        return PassagePreparation(None, "missing_retrieval_text")
    sha = _resolve_source_sha(passage)
    if sha is None:
        return PassagePreparation(None, "missing_invalid_or_conflicting_source_sha256")
    raw_spans = passage.get("spans")
    if not isinstance(raw_spans, list) or not raw_spans:
        return PassagePreparation(None, "missing_citation_spans")

    spans: list[dict[str, Any]] = []
    for raw_span in raw_spans:
        if not isinstance(raw_span, Mapping):
            return PassagePreparation(None, "malformed_citation_span")
        span = dict(raw_span)
        for field in ("asset_sha256", "sha"):
            existing = span.get(field)
            if existing is not None and str(existing).strip().lower() != sha:
                return PassagePreparation(None, "conflicting_span_source_sha256")
        span["asset_sha256"] = sha
        spans.append(span)

    page = _resolve_page(spans)
    if page is None:
        return PassagePreparation(None, "page_missing_or_ambiguous")
    section = _resolve_section(spans, passage.get("section_label"))
    if section is None:
        return PassagePreparation(None, "section_missing_or_ambiguous")
    jurisdiction, ambiguous_jurisdiction = _resolve_jurisdiction(passage)
    if ambiguous_jurisdiction:
        return PassagePreparation(None, "multiple_jurisdictions")

    # Preserve every original field and the exact original text (including whitespace).
    passage.update(
        {
            "chunk_id": str(chunk_id).strip(),
            "sha": sha,
            "asset_sha256": sha,
            "spans": spans,
            "page": page,
            "section": section,
            "issuer": passage.get("issuer") or passage.get("issuer_name") or passage.get("publisher"),
            "jurisdiction": jurisdiction,
            "edition": passage.get("edition") or passage.get("edition_label"),
        }
    )
    return PassagePreparation(passage)


class RAGService:
    """Synchronous research-only orchestration; model instance is supplied by caller."""

    def __init__(
        self,
        retrieval_pipeline: Any,
        authorization_adapter: Any,
        generator: Any,
        verifier: Callable[[dict[str, Any]], dict[str, Any]],
        *,
        max_input: int = 4096,
        max_new_tokens: int = 512,
    ) -> None:
        if type(max_input) is not int or max_input <= 0:
            raise ValueError("max_input must be a positive integer")
        if type(max_new_tokens) is not int or max_new_tokens <= 0:
            raise ValueError("max_new_tokens must be a positive integer")
        self.retrieval_pipeline = retrieval_pipeline
        self.authorization_adapter = authorization_adapter
        self.generator = generator
        self.verifier = verifier
        self.max_input = max_input
        self.max_new_tokens = max_new_tokens

    def answer(
        self,
        *,
        original_question: str,
        retrieval_query: str,
        processed_query: Any,
        requested_language: str,
        top_k: int = 5,
        candidate_k: int = 20,
        search_options: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(original_question, str) or not original_question.strip():
            raise ValueError("original_question must be non-empty")
        if not isinstance(retrieval_query, str) or not retrieval_query.strip():
            raise ValueError("retrieval_query must be non-empty")
        if requested_language not in {"fr", "ar", "en"}:
            raise ValueError("requested_language must explicitly be fr, ar, or en")
        if type(top_k) is not int or type(candidate_k) is not int or not (candidate_k >= top_k >= 1):
            raise ValueError("Require candidate_k >= top_k >= 1")
        processed_payload = _processed_query_payload(processed_query)

        options = dict(search_options or {})
        reserved = {"mode", "top_k", "candidate_k", "allow_research_only"}
        overlap = reserved.intersection(options)
        if overlap:
            raise ValueError(f"Cannot override required retrieval options: {sorted(overlap)}")

        retrieval = self.retrieval_pipeline.search(
            retrieval_query,
            mode="hybrid",
            top_k=top_k,
            candidate_k=candidate_k,
            allow_research_only=True,
            **options,
        )
        if not isinstance(retrieval, Mapping):
            raise TypeError("RetrievalPipeline.search() must return a mapping")
        status = retrieval.get("evidence_status")
        if status not in {"retrieved", "insufficient"}:
            raise ValueError(f"Unknown retrieval evidence_status: {status!r}")
        raw_results = retrieval.get("results") or []
        if not isinstance(raw_results, list):
            raise TypeError("Retrieval result 'results' must be a list")
        if status == "insufficient":
            raw_results = []

        prepared_rows: list[dict[str, Any]] = []
        rejected_rows: list[dict[str, str]] = []
        seen_ids: set[str] = set()
        for raw in raw_results:
            if not isinstance(raw, Mapping):
                rejected_rows.append({"chunk_id": "<unknown>", "reason": "malformed_result"})
                continue
            raw_id = raw.get("chunk_id")
            key = str(raw_id) if raw_id is not None else "<missing>"
            if key in seen_ids:
                # Do not silently deduplicate or reorder retrieval results.
                raise ValueError(f"Retrieval pipeline returned duplicate chunk_id: {key}")
            seen_ids.add(key)
            prepared = prepare_passage_for_generator(raw)
            if prepared.passage is None:
                rejected_rows.append({"chunk_id": key, "reason": prepared.reason or "invalid_passage"})
                continue
            prepared_rows.append(prepared.passage)

        # Explicit whole-passage repacking. Keep the retrieval order and drop only
        # the last complete passage after the generator reports overlength.
        attempted_rows = list(prepared_rows)
        generation: dict[str, Any] | None = None
        authorized_rows: list[dict[str, Any]] = []
        repack_attempts = 0
        while True:
            repack_attempts += 1
            if attempted_rows:
                # Import lazily so pure preparation tests do not need a database module.
                from retrieval.authorization import build_processing_decisions
                decisions = build_processing_decisions(self.authorization_adapter, attempted_rows)
                # Authorization is a batch boundary: never send a partial subset if
                # any retrieved selected passage lacks a current positive decision.
                if set(decisions) != {str(row["chunk_id"]) for row in attempted_rows}:
                    raise PermissionError("Missing authorization decision for one or more passages")
                for row in attempted_rows:
                    decision = decisions[str(row["chunk_id"])]
                    if not getattr(decision, "eligible", False):
                        raise PermissionError(f"Passage {row['chunk_id']} is not authorized")
                authorized_rows = attempted_rows
            else:
                decisions = {}
                authorized_rows = []

            # Exact Amine LocalGenerator signature: question, language, passages
            # are positional; decisions and token limits are keyword-only.
            generation = self.generator.generate(
                original_question,
                requested_language,
                authorized_rows,
                decisions=decisions,
                max_input=self.max_input,
                max_new_tokens=self.max_new_tokens,
            )
            if not isinstance(generation, Mapping):
                raise TypeError("LocalGenerator.generate() must return a mapping")
            metrics = generation.get("metrics") or {}
            if not isinstance(metrics, Mapping):
                raise TypeError("Generator metrics must be a mapping")
            if metrics.get("status") != "overlength" or len(authorized_rows) <= 1:
                break
            attempted_rows = authorized_rows[:-1]

        generation = dict(generation)
        generation_metrics = dict(generation.get("metrics") or {})
        generation_response = generation.get("response")
        if not isinstance(generation_response, Mapping):
            raise TypeError("Generator response must be a mapping")
        generation_response = dict(generation_response)
        generation_evidence = generation.get("evidence") or []
        if not isinstance(generation_evidence, list):
            raise TypeError("Generator evidence must be a list")

        # Retain source spans separately while sending the exact evidence array
        # returned by Qwen's generator to Sara, without enriching or replacing it.
        rows_by_id = {str(row["chunk_id"]): row for row in authorized_rows}
        citation_sidecar: list[dict[str, Any]] = []
        for item in generation_evidence:
            if not isinstance(item, Mapping):
                raise ValueError("Generator returned malformed evidence")
            chunk_id = str(item.get("chunk_id", ""))
            source = rows_by_id.get(chunk_id)
            if source is None:
                raise ValueError(f"Generator evidence references unknown chunk: {chunk_id}")
            citation_sidecar.append(
                {
                    "citation_id": item.get("citation_id"),
                    "chunk_id": chunk_id,
                    "asset_sha256": item.get("asset_sha256"),
                    "digest": source.get("digest"),
                    "title": source.get("title_as_published") or source.get("title"),
                    "document_key": source.get("document_key"),
                    "language": source.get("language_tag") or source.get("document_language"),
                    "issuer": item.get("issuer"),
                    "page": item.get("page"),
                    "section": item.get("section"),
                    "jurisdiction": item.get("jurisdiction"),
                    "edition": item.get("edition"),
                    "spans": source.get("spans", []),
                }
            )

        verification_request = {
            "question": original_question,
            "processed_query": processed_payload,
            "evidence": generation_evidence,
            "response": generation_response,
        }
        verification = self.verifier(verification_request)
        if not isinstance(verification, Mapping):
            raise TypeError("verify_response() must return a mapping")
        verification = dict(verification)
        action = verification.get("final_action")
        status = generation_metrics.get("status")

        # Only a status=ok candidate may be released. Every non-ok generator
        # status is discarded, even if a test double or future implementation
        # accidentally supplies answer prose.
        if status == "ok" and action in {"return_answer", "return_with_caveat"}:
            final_text = generation_response.get("answer", ABSTAIN)
            if not isinstance(final_text, str) or not final_text.strip():
                final_text = ABSTAIN
        else:
            final_text = ABSTAIN

        return {
            "answer": final_text,
            "response": generation_response,
            "generation_metrics": generation_metrics,
            "verification": verification,
            "final_action": action,
            "caveats": verification.get("caveats") or [],
            "evidence": generation_evidence,
            "citations": citation_sidecar,
            "retrieval": {
                "query": retrieval.get("query", retrieval_query),
                "mode": retrieval.get("mode", "hybrid"),
                "evidence_status": retrieval.get("evidence_status"),
                "candidate_count": retrieval.get("candidate_count"),
                "filtered_out_count": retrieval.get("filtered_out_count"),
                "reranker_latency_seconds": retrieval.get("reranker_latency_seconds"),
            },
            "rejected_passages": rejected_rows,
            "repack_attempts": repack_attempts,
            "scope": {
                "research_only": True,
                "clinical_use_allowed": False,
                "notice": (
                    "Research-only R1 evidence. The current R1 research view does not expose "
                    "jurisdiction, authority classification, or document type. This output "
                    "must not be presented as official Algerian clinical guidance."
                ),
            },
        }
