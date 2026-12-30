"""Adapter around MedQuery's existing E5-small encoder and dense retrieval."""

from __future__ import annotations

from typing import Any

from ingestion.embeddings import DEFAULT_MODEL, LocalE5Encoder, get_model_spec
from ingestion.storage import research_retrieve

from .filters import RetrievalFilters, filter_passages


class DenseRetriever:
    """Use the repository's pinned E5 encoder and existing pgvector search."""

    def __init__(
        self,
        conn,
        *,
        encoder: LocalE5Encoder | None = None,
        model_name: str = DEFAULT_MODEL,
        model_revision: str | None = None,
        device: str = "auto",
        local_files_only: bool = False,
        metadata_by_chunk_id: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.conn = conn
        self.metadata_by_chunk_id = metadata_by_chunk_id or {}
        self.model_name = model_name
        self.model_revision = model_revision
        self.encoder = encoder or LocalE5Encoder(
            get_model_spec(model_name, revision=model_revision),
            local_files_only=local_files_only,
            device=device,
        )

    def search(
        self,
        query: str,
        *,
        top_k: int = 10,
        candidate_pool: int | None = None,
        filters: RetrievalFilters | None = None,
        allow_research_only: bool = False,
    ) -> list[dict[str, Any]]:
        if not allow_research_only:
            raise PermissionError(
                "Dense research retrieval requires allow_research_only=True; "
                "the underlying storage function accesses unapproved staged data."
            )
        if not query or not query.strip():
            return []
        if top_k < 1:
            raise ValueError("top_k must be >= 1")

        filters = filters or RetrievalFilters()
        # Fetch extra candidates before applying non-language metadata filters,
        # otherwise filtering a small top-k list can return too few passages.
        pool = max(top_k, candidate_pool or top_k * 10)
        vectors, _lengths = self.encoder.encode_queries([query], batch_size=1)

        if getattr(self.conn, "is_r1_adapter", False):
            # Use R1's existing precomputed E5 vectors.
            raw = self.conn.dense_search(
                vectors[0],
                top_k=top_k,
                candidate_pool=pool,
                languages=filters.languages,
                exclude_educational=filters.exclude_educational,
            )
        else:
            # Preserve the original V1 retrieval implementation.
            language_tag = filters.languages[0] if len(filters.languages) == 1 else None

            raw = research_retrieve(
                self.conn,
                vectors[0],
                model_name=self.model_name,
                model_revision=self.model_revision,
                limit=pool,
                language_tag=language_tag,
                allow_research_only=True,
                exclude_educational=filters.exclude_educational,
            )

        prepared = []
        for rank, result in enumerate(raw, start=1):
            item = dict(result)
            metadata = self.metadata_by_chunk_id.get(str(item.get("chunk_id")), {})
            # Enrich dense hits with the full corpus metadata used by BM25 filters.
            for field, value in metadata.items():
                if item.get(field) is None and value is not None:
                    item[field] = value
            item["retrieval_method"] = "dense"
            item["dense_score"] = float(item.get("cosine_similarity", 0.0))
            item["score"] = item["dense_score"]
            item["rank"] = rank
            # The existing retrieval function does not expose every optional
            # filter field. Add known metadata from its returned source fields.
            item["document_type"] = item.get("document_type")
            item["authority"] = item.get("authority")
            prepared.append(item)

        # Apply the shared filter implementation. Missing metadata is not
        # guessed; a filter that requires it will not match that candidate.
        filtered = filter_passages(prepared, filters)
        for rank, item in enumerate(filtered[:top_k], start=1):
            item["rank"] = rank
        return filtered[:top_k]
