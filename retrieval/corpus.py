"""Load research-eligible MedQuery passages with exact source citations."""

from __future__ import annotations

import json
from typing import Any, Mapping


RESEARCH_CORPUS_SQL = r"""
SELECT
    c.id AS chunk_id,
    c.extraction_id,
    c.section_id,
    c.ordinal,
    c.language_tag,
    c.retrieval_text,
    v.id AS version_id,
    v.status AS version_status,
    v.use_status,
    v.title_as_published,
    v.edition_label,
    v.geographic_scope,
    d.id AS document_id,
    issuer.name AS issuer_name,
    issuer.country_code AS issuer_country_code,
    sec.section_label,
    sec.heading,
    COALESCE(ia.source_metadata, '{}'::jsonb) AS source_metadata,
    ARRAY(
        SELECT vc.country_code::text
        FROM medical_rag.version_countries vc
        WHERE vc.version_id = v.id
        ORDER BY vc.country_code
    ) AS jurisdiction_codes,
    ARRAY(
        SELECT mt.label
        FROM medical_rag.version_topics vt
        JOIN medical_rag.medical_topics mt ON mt.id = vt.topic_id
        WHERE vt.version_id = v.id
        ORDER BY mt.label
    ) AS specialties,
    ARRAY(
        SELECT dc.category_code
        FROM medical_rag.document_categories dc
        WHERE dc.document_id = d.id
        ORDER BY dc.category_code
    ) AS categories,
    COALESCE(citations.spans, '[]'::jsonb) AS spans
FROM medical_rag.chunks c
JOIN medical_rag.extractions e ON e.id = c.extraction_id
JOIN medical_rag.document_versions v ON v.id = e.version_id
JOIN medical_rag.documents d ON d.id = v.document_id
JOIN medical_rag.sources issuer ON issuer.id = d.issuer_id
LEFT JOIN medical_rag.sections sec ON sec.id = c.section_id
LEFT JOIN LATERAL (
    SELECT ia2.source_metadata
    FROM medical_rag.ingestion_attempts ia2
    WHERE ia2.extraction_id = e.id
    ORDER BY ia2.attempt_no DESC, ia2.id DESC
    LIMIT 1
) ia ON TRUE
LEFT JOIN LATERAL (
    SELECT jsonb_agg(
        jsonb_build_object(
            'span_no', s.span_no,
            'page_index', p.page_index,
            'printed_page_label', p.printed_page_label,
            'storage_uri', a.storage_uri,
            'asset_sha256', encode(a.sha256, 'hex'),
            'char_start', s.char_start,
            'char_end', s.char_end,
            'source_anchor', s.source_anchor,
            'bbox', s.bbox,
            'cited_text', substring(p.source_text FROM s.char_start + 1 FOR s.char_end - s.char_start)
        ) ORDER BY s.span_no
    ) AS spans
    FROM medical_rag.chunk_spans s
    JOIN medical_rag.extracted_pages p ON p.id = s.page_id
    JOIN medical_rag.document_assets a ON a.id = p.asset_id
    WHERE s.chunk_id = c.id
) citations ON TRUE
WHERE e.status = 'completed'
  AND c.table_id IS NULL
  AND v.use_status IS NOT NULL
  AND lower(v.use_status::text) NOT IN ('restricted', 'prohibited', 'held', 'excluded')
  AND lower(COALESCE(ia.source_metadata->>'phase2_classification', '')) NOT IN ('educational', 'held', 'excluded')
  AND lower(COALESCE(ia.source_metadata->>'intake_review', '')) NOT IN ('hold', 'held', 'exclude', 'excluded', 'rejected')
ORDER BY c.id
"""


def _decode_metadata(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, str) and value.strip():
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return decoded if isinstance(decoded, dict) else {}
    return {}


def load_research_corpus(conn, *, allow_research_only: bool = False) -> list[dict[str, Any]]:
    """Load staged research passages; this does not grant clinical approval.

    The SQL retains the existing Database V1 eligibility boundary: completed
    text chunks, non-table chunks, non-restricted/non-prohibited versions, and
    ingestion records not explicitly marked educational/held/excluded.
    Additional metadata/evidence filters are applied in retrieval.filters.
    """
    if not allow_research_only:
        raise PermissionError(
            "Loading staged research passages requires allow_research_only=True; "
            "this is not a clinical-serving corpus."
        )

    # R1 uses its own private, read-only database adapter.
    # Preserve the existing V1 SQL path for backward compatibility.
    if getattr(conn, "is_r1_adapter", False):
        return conn.load_research_corpus()

    cursor = conn.execute(RESEARCH_CORPUS_SQL)
    columns = [column.name for column in cursor.description]
    rows = cursor.fetchall()

    passages: list[dict[str, Any]] = []
    for row in rows:
        item = dict(zip(columns, row))
        metadata = _decode_metadata(item.get("source_metadata"))
        item["source_metadata"] = metadata

        # Flatten frequently used ingestion metadata so every retrieval method
        # sees the same filterable fields while retaining the original object.
        for field in (
            "document_type",
            "authority",
            "phase2_classification",
            "intake_review",
        ):
            if item.get(field) is None:
                item[field] = metadata.get(field)

        # Explicit aliases used in CSV/reporting and downstream adapters.
        item["document_language"] = item.get("language_tag")
        item["jurisdiction"] = item.get("jurisdiction_codes") or []
        item["specialty"] = item.get("specialties") or []

        passages.append(item)

    return passages
