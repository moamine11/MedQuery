"""R1 corpus (corpus.* / serving.*) adapter for MedQuery retrieval and orchestration.

Bridges the frozen R1 schema (serving.research_fast / corpus.research) to:
- retrieval.bm25.BM25Index and RetrievalFilters
- experiments.adaptation.generator.LocalGenerator (or remote GPU worker)
- verification.verify.verify_response
- Dalil web application API shapes
"""

from __future__ import annotations

import json
import re
from typing import Any, Mapping, Sequence

from .bm25 import BM25Index
from .filters import RetrievalFilters, apply_jurisdiction_priority, filter_passages
from .postprocessing import deduplicate_passages


R1_SERVING_SQL = """
SELECT
    chunk_id,
    asset_sha256,
    digest,
    language,
    retrieval_text,
    document_key,
    title,
    publisher,
    publisher_norm,
    evidence_role,
    currency,
    temporary,
    spans,
    section_label,
    heading,
    ordinal,
    source_path,
    edition_label,
    published_on,
    specialty,
    source_type
FROM serving.research_fast
ORDER BY chunk_id
"""


def normalize_publisher(publisher: str | None) -> str:
    raw = (publisher or "").strip()
    low = raw.lower()
    if not raw or low == "unknown":
        return "Unknown"
    if low in {"has", "haute autorité de santé", "haute autorite de sante"}:
        return "Haute Autorité de Santé (HAS)"
    if low in {"who", "world health organization"}:
        return "World Health Organization (WHO)"
    if low.startswith("ministère de la santé (algérie)") or low.startswith("ministere de la sante (algerie)"):
        return "Ministère de la Santé (Algérie)"
    return raw


def infer_country(publisher_norm: str | None, source_path: str | None = None) -> str:
    pub = (publisher_norm or "").lower()
    path = (source_path or "").lower()
    if "algérie" in pub or "algerie" in pub or "algérienne" in pub or "algerienne" in pub or "dza" in path:
        return "DZ"
    if "haute autorité de santé" in pub or pub == "has" or "spilf" in pub or "sfd" in pub or "french" in pub:
        return "FR"
    if "world health organization" in pub or "who" == pub or "kdigo" in pub or "gina" in pub or "gold" in pub:
        return "INT"
    if "maroc" in pub:
        return "MA"
    if "liban" in pub:
        return "LB"
    if "nice" in pub or "sign" in pub:
        return "UK"
    if "idsa" in pub or "aha" in pub or "ats" in pub or "uspstf" in pub or "aan" in pub or "acr" in pub:
        return "US"
    if "esc" in pub or "esh" in pub or "easl" in pub or "escmid" in pub or "ers" in pub:
        return "EU"
    return "INT"


def map_dalil_categories(source_type: str | None, publisher_norm: str | None) -> list[str]:
    cats: list[str] = []
    st = (source_type or "").lower()
    if st == "clinical_protocols_ministry_directives":
        cats.append("moh")
    elif st == "treatment_protocols":
        cats.append("treatment")
    elif st == "therapeutic_guidelines":
        cats.append("therapeutic")
    elif st == "pharmaceutical_formularies":
        cats.append("formulary")
    if "world health organization" in (publisher_norm or "").lower():
        if "who" not in cats:
            cats.append("who")
    return cats or ["therapeutic"]


def extract_year(published_on: str | None, edition_label: str | None, title: str | None) -> int | None:
    for val in (published_on, edition_label, title):
        if not val:
            continue
        m = re.search(r"\b(199\d|20[0-2]\d)\b", str(val))
        if m:
            return int(m.group(1))
    return None


def first_verified_page(spans: Any) -> int | None:
    if isinstance(spans, str):
        try:
            spans = json.loads(spans)
        except Exception:
            return None
    if not isinstance(spans, list) or not spans:
        return None
    pages = {
        int(sp["physical_page"])
        for sp in spans
        if isinstance(sp, Mapping) and sp.get("physical_page") is not None
    }
    if len(pages) == 1:
        return next(iter(pages))
    # Multi-page chunk: return earliest page for UI jump, while keeping spans intact
    return min(pages) if pages else None


def map_r1_row_to_passage(row: Mapping[str, Any]) -> dict[str, Any]:
    pub_norm = row.get("publisher_norm") or normalize_publisher(row.get("publisher"))
    country = infer_country(pub_norm, row.get("source_path"))
    spans = row.get("spans") or []
    if isinstance(spans, str):
        spans = json.loads(spans)
    page = first_verified_page(spans)
    section = row.get("section_label") or row.get("heading") or "—"
    categories = map_dalil_categories(row.get("source_type"), pub_norm)
    year = extract_year(row.get("published_on"), row.get("edition_label"), row.get("title"))

    return {
        "chunk_id": str(row["chunk_id"]),
        "asset_sha256": str(row["asset_sha256"]),
        "digest": row.get("digest"),
        "language_tag": row.get("language") or "fr",
        "retrieval_text": row.get("retrieval_text") or "",
        "document_id": str(row["asset_sha256"]),
        "document_key": row.get("document_key"),
        "title_as_published": row.get("title") or "Untitled document",
        "issuer_name": pub_norm,
        "issuer_country_code": country,
        "jurisdiction_codes": [country],
        "evidence_role": row.get("evidence_role") or "supporting",
        "currency": row.get("currency") or "unverified",
        "temporary": bool(row.get("temporary", False)),
        "edition_label": row.get("edition_label") or (str(year) if year else "Unverified edition"),
        "published_on": row.get("published_on"),
        "year": year,
        "specialties": [row["specialty"]] if row.get("specialty") else [],
        "categories": categories,
        "source_type": row.get("source_type"),
        "section_label": section,
        "heading": row.get("heading"),
        "ordinal": row.get("ordinal"),
        "page": page,
        "spans": spans,
        "use_status": "research_only",
        "version_status": "staged",
        "eligible": True,
        "authority_level": "national" if country == "DZ" else ("international" if country == "INT" else "foreign"),
        "document_type": row.get("source_type") or "therapeutic_guidelines",
    }


def load_r1_research_corpus(
    conn,
    *,
    allow_research_only: bool = False,
    include_educational: bool = False,
    include_temporary: bool = True,
) -> list[dict[str, Any]]:
    if not allow_research_only:
        raise PermissionError("R1 corpus is research-only. Pass allow_research_only=True.")
    with conn.cursor() as cur:
        cur.execute(R1_SERVING_SQL)
        cols = [d.name for d in cur.description]
        passages = []
        for tup in cur.fetchall():
            row = dict(zip(cols, tup))
            if not include_educational and row.get("evidence_role") == "educational":
                continue
            if not include_temporary and row.get("temporary"):
                continue
            passages.append(map_r1_row_to_passage(row))
    return passages


def build_verification_evidence(passages: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Convert ranked R1 passages into VERIFICATION_CONTRACT.md evidence items (C1..Cn)."""
    evidence = []
    for idx, p in enumerate(passages, start=1):
        evidence.append({
            "citation_id": f"C{idx}",
            "chunk_id": str(p["chunk_id"]),
            "asset_sha256": str(p["asset_sha256"]),
            "text": p["retrieval_text"],
            "page": p.get("page") or 1,
            "section": p.get("section_label") or "—",
            "issuer": p.get("issuer_name") or "Unknown",
            "jurisdiction": p.get("issuer_country_code") or "INT",
            "edition": p.get("edition_label") or "Unverified edition",
            "eligible": bool(p.get("eligible", True)),
        })
    return evidence


def convert_c_labels_to_dalil(
    answer_text: str,
    evidence: Sequence[Mapping[str, Any]],
    passages: Sequence[Mapping[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Convert [C1] markers to Dalil [1] markers and build Dalil citation cards."""
    passage_by_chunk = {str(p["chunk_id"]): p for p in passages}
    used_ids: list[str] = []
    for m in re.finditer(r"\[(C\d+)\]", answer_text):
        cid = m.group(1)
        if cid not in used_ids:
            used_ids.append(cid)

    ev_by_id = {str(e["citation_id"]): e for e in evidence}
    id_to_num = {cid: i + 1 for i, cid in enumerate(used_ids)}

    converted = re.sub(
        r"\[(C\d+)\]",
        lambda m: f"[{id_to_num[m.group(1)]}]" if m.group(1) in id_to_num else m.group(0),
        answer_text,
    )

    citations: list[dict[str, Any]] = []
    for cid, num in id_to_num.items():
        ev = ev_by_id.get(cid)
        if not ev:
            continue
        p = passage_by_chunk.get(str(ev["chunk_id"]), {})
        spans = p.get("spans") or []
        first_bbox = spans[0].get("bbox") if spans and isinstance(spans[0], Mapping) else None
        citations.append({
            "n": num,
            "citation_id": cid,
            "chunk_id": str(ev["chunk_id"]),
            "document_id": str(ev["asset_sha256"]),
            "title": p.get("title_as_published") or "Untitled document",
            "publisher": ev.get("issuer") or "Unknown",
            "edition": ev.get("edition") or "Unverified edition",
            "jurisdiction": ev.get("jurisdiction") or "INT",
            "section": ev.get("section") or "—",
            "page": int(ev.get("page") or 1),
            "language": p.get("language_tag") or "fr",
            "highlight": {
                "anchor": f"c-{str(ev['chunk_id'])[:16]}",
                "bbox": first_bbox,
            } if first_bbox else None,
        })

    return converted, citations


class R1BM25Retriever:
    """Fast local BM25 retriever over R1 serving.research_fast with DZ boost."""

    def __init__(
        self,
        passages: Sequence[dict[str, Any]],
        *,
        k1: float = 1.5,
        b: float = 0.75,
        preferred_country: str = "DZ",
        jurisdiction_boost: float = 0.03,
    ) -> None:
        self.passages = list(passages)
        self.index = BM25Index(self.passages, k1=k1, b=b)
        self.preferred_country = preferred_country
        self.jurisdiction_boost = jurisdiction_boost

    def search(
        self,
        queries: Sequence[str],
        *,
        top_k: int = 5,
        candidate_k: int = 30,
        filters: RetrievalFilters | None = None,
    ) -> list[dict[str, Any]]:
        filters = filters or RetrievalFilters()
        merged: dict[str, dict[str, Any]] = {}
        for q_idx, q in enumerate(queries):
            if not q or not q.strip():
                continue
            hits = self.index.search(q, top_k=candidate_k, filters=filters)
            weight = 1.0 if q_idx == 0 else 0.85
            for hit in hits:
                cid = str(hit["chunk_id"])
                score = float(hit.get("score", 0.0)) * weight
                if cid not in merged or score > merged[cid]["score"]:
                    item = dict(hit)
                    item["score"] = score
                    merged[cid] = item

        ranked = sorted(merged.values(), key=lambda x: x["score"], reverse=True)
        ranked = deduplicate_passages(ranked)
        ranked = apply_jurisdiction_priority(
            ranked,
            preferred_country=self.preferred_country,
            boost=self.jurisdiction_boost,
        )
        return ranked[:top_k]
