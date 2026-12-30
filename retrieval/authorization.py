"""Map R1 research passages to authoritative academic-processing decisions."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from ingestion.academic_policy import ProcessingDecision, processing_decision


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

_ELIGIBILITY_SQL = """
SELECT COALESCE(
    json_agg(
        json_build_object(
            'sha', sha,
            'asset_metadata', asset_metadata,
            'version_metadata', version_metadata,
            'batch_authorization', batch_authorization,
            'asset_status', asset_status,
            'version_status', version_status,
            'eligible', eligible
        ) ORDER BY sha
    ),
    '[]'::json
)::text
FROM rag_access.eligibility_core
WHERE eligible IS TRUE
  AND sha IN (
      SELECT DISTINCT sha
      FROM rag_access.research_core
      WHERE temporary IS FALSE
  );
"""


def _object(value: Any, field: str) -> dict[str, Any]:
    """Accept JSON objects; reject malformed metadata instead of guessing."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be a JSON object.")
    return dict(value)


def _source_sha(passage: Mapping[str, Any]) -> str:
    """Resolve exactly one source PDF hash for a retrieved passage."""
    candidates: set[str] = set()

    for field in ("asset_sha256", "sha", "source_sha256"):
        value = passage.get(field)
        if value is not None and str(value).strip():
            candidates.add(str(value).strip().lower())

    spans = passage.get("spans") or []
    if not isinstance(spans, Sequence) or isinstance(spans, (str, bytes)):
        raise ValueError("Passage citation spans must be a sequence.")

    for span in spans:
        if not isinstance(span, Mapping):
            raise ValueError("Malformed citation span.")
        for field in ("asset_sha256", "sha"):
            value = span.get(field)
            if value is not None and str(value).strip():
                candidates.add(str(value).strip().lower())

    if len(candidates) != 1:
        raise ValueError(
            "Passage must resolve to exactly one source PDF SHA-256; "
            f"found {len(candidates)} candidates."
        )

    sha = candidates.pop()
    if not _SHA256_RE.fullmatch(sha):
        raise ValueError("Passage has an invalid source SHA-256.")
    return sha


def load_eligibility_index(adapter: Any) -> dict[str, dict[str, Any]]:
    """Load only eligible metadata corresponding to the non-temporary R1 core."""
    output = adapter._run_psql(_ELIGIBILITY_SQL)
    rows = adapter._decode_json_output(output)

    if not isinstance(rows, list):
        raise RuntimeError("R1 eligibility query did not return a JSON array.")

    index: dict[str, dict[str, Any]] = {}

    for row in rows:
        if not isinstance(row, Mapping):
            raise RuntimeError("Malformed R1 eligibility record.")

        sha = str(row.get("sha") or "").strip().lower()
        if not _SHA256_RE.fullmatch(sha):
            raise RuntimeError("R1 returned an invalid eligibility SHA-256.")

        if sha in index:
            raise RuntimeError(
                f"Ambiguous eligibility metadata for source SHA {sha[:12]}."
            )

        if row.get("eligible") is not True:
            raise PermissionError(
                f"R1 eligibility view returned a non-eligible source: {sha[:12]}."
            )

        index[sha] = dict(row)

    return index


def _make_decision(row: Mapping[str, Any]) -> ProcessingDecision:
    """Re-evaluate the stored authorization with the shared Python policy."""
    version = _object(row.get("version_metadata"), "version_metadata")
    asset = _object(row.get("asset_metadata"), "asset_metadata")

    version_reuse = _object(version.get("reuse"), "version reuse")
    asset_reuse = _object(asset.get("reuse"), "asset reuse")

    version_reuse["use_status"] = (
        row.get("version_status") or version_reuse.get("use_status") or "unknown"
    )
    asset_reuse["use_status"] = (
        row.get("asset_status") or asset_reuse.get("use_status") or "unknown"
    )

    version["reuse"] = version_reuse
    asset["reuse"] = asset_reuse

    batch = row.get("batch_authorization")
    if batch is not None and not isinstance(batch, Mapping):
        raise ValueError("R1 batch authorization must be a JSON object or null.")

    decision = processing_decision(
        record=version,
        asset=asset,
        batch_authorization=dict(batch) if batch is not None else None,
    )

    if not decision.eligible:
        reasons = ", ".join(decision.hold_reasons)
        raise PermissionError(
            f"Python academic policy rejected an R1-eligible source: "
            f"{decision.outcome}; reasons={reasons}"
        )

    return decision


def build_processing_decisions(
    adapter: Any,
    passages: Sequence[Mapping[str, Any]],
) -> dict[str, ProcessingDecision]:
    """
    Build the exact chunk_id -> ProcessingDecision mapping required by
    experiments.adaptation.generator.LocalGenerator.generate().
    """
    if not passages:
        return {}

    eligibility = load_eligibility_index(adapter)
    decisions: dict[str, ProcessingDecision] = {}

    for passage in passages:
        if not isinstance(passage, Mapping):
            raise ValueError("Every retrieved passage must be a mapping.")

        chunk_id = passage.get("chunk_id", passage.get("id"))
        if chunk_id is None or not str(chunk_id).strip():
            raise ValueError("Retrieved passage has no chunk_id.")

        chunk_id = str(chunk_id)
        if chunk_id in decisions:
            raise ValueError(f"Duplicate retrieved chunk_id: {chunk_id}.")

        if passage.get("eligible", True) is not True:
            raise PermissionError(
                f"Passage {chunk_id} is explicitly marked ineligible."
            )

        sha = _source_sha(passage)
        row = eligibility.get(sha)

        if row is None:
            raise PermissionError(
                f"No eligible R1 authorization record for passage {chunk_id}."
            )

        decisions[chunk_id] = _make_decision(row)

    return decisions
