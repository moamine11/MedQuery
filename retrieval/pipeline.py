"""Composable BM25, E5 dense, hybrid RRF, reranking, and post-processing."""

from __future__ import annotations

from typing import Any

from .bm25 import BM25Index
from .corpus import load_research_corpus
from .dense import DenseRetriever
from .filters import RetrievalFilters, apply_jurisdiction_priority, filter_passages
from .fusion import reciprocal_rank_fusion
from .postprocessing import apply_evidence_threshold, deduplicate_passages


class RetrievalPipeline:
    """Research evaluation pipeline over the MedQuery PostgreSQL database.

    All retrieval is explicitly research-only while Database V1 remains staged.
    This pipeline must not be exposed as a clinical-serving endpoint.
    """

    def __init__(
        self,
        conn,
        *,
        corpus: list[dict[str, Any]] | None = None,
        dense_retriever: DenseRetriever | None = None,
        reranker=None,
        allow_research_only: bool = False,
        bm25_k1: float = 1.5,
        bm25_b: float = 0.75,
        rrf_k: int = 60,
        preferred_country: str = "DZ",
        jurisdiction_boost: float = 0.03,
    ) -> None:
        if not allow_research_only:
            raise PermissionError(
                "RetrievalPipeline uses staged research passages. "
                "Pass allow_research_only=True for offline evaluation."
            )

        self.conn = conn
        self.corpus = corpus if corpus is not None else load_research_corpus(
            conn, allow_research_only=True
        )
        self.corpus_by_id = {
            str(item["chunk_id"]): item
            for item in self.corpus
            if item.get("chunk_id") is not None
        }

        # Never create neighbor keys from missing extraction IDs or ordinals.
        self.corpus_by_stream_ordinal: dict[tuple[Any, int], dict[str, Any]] = {}
        for item in self.corpus:
            extraction_id = item.get("extraction_id")
            ordinal = item.get("ordinal")
            if extraction_id is None or ordinal is None:
                continue
            try:
                ordinal_int = int(ordinal)
            except (TypeError, ValueError):
                continue
            self.corpus_by_stream_ordinal[(extraction_id, ordinal_int)] = item

        self.bm25 = BM25Index(self.corpus, k1=bm25_k1, b=bm25_b)
        self.dense = dense_retriever
        self.reranker = reranker
        self.rrf_k = rrf_k
        self.preferred_country = preferred_country
        self.jurisdiction_boost = jurisdiction_boost

    def search(
        self,
        query: str,
        *,
        mode: str = "hybrid",
        top_k: int = 5,
        candidate_k: int = 50,
        filters: RetrievalFilters | None = None,
        rerank: bool = False,
        minimum_reranker_score: float | None = None,
        expand_context: bool = False,
        allow_research_only: bool = False,
    ) -> dict[str, Any]:
        if not allow_research_only:
            raise PermissionError("Pass allow_research_only=True for research-only retrieval.")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if mode not in {"bm25", "dense", "hybrid"}:
            raise ValueError("mode must be one of: bm25, dense, hybrid")
        if top_k < 1 or candidate_k < top_k:
            raise ValueError("Require candidate_k >= top_k >= 1")
        if minimum_reranker_score is not None and not rerank:
            raise ValueError("minimum_reranker_score requires rerank=True")
        if expand_context and (not rerank or minimum_reranker_score is None):
            raise ValueError(
                "Context expansion requires reranking and a threshold calibrated "
                "on a development set."
            )

        filters = filters or RetrievalFilters()

        if mode in {"dense", "hybrid"} and self.dense is None:
            self.dense = DenseRetriever(
                self.conn,
                metadata_by_chunk_id=self.corpus_by_id,
            )

        if mode == "bm25":
            raw_candidates = self.bm25.search(
                query, top_k=candidate_k, filters=filters
            )
        elif mode == "dense":
            raw_candidates = self.dense.search(
                query,
                top_k=candidate_k,
                candidate_pool=max(candidate_k * 10, 50),
                filters=filters,
                allow_research_only=True,
            )
        else:
            lexical = self.bm25.search(
                query, top_k=candidate_k, filters=filters
            )
            semantic = self.dense.search(
                query,
                top_k=candidate_k,
                candidate_pool=max(candidate_k * 10, 50),
                filters=filters,
                allow_research_only=True,
            )
            raw_candidates = reciprocal_rank_fusion(
                {"bm25": lexical, "dense": semantic},
                k=self.rrf_k,
                top_k=candidate_k,
            )

        # Reapply identical evidence/metadata filters after candidate merging.
        # This is important because dense search can enrich metadata after the
        # database's initial nearest-neighbor query.
        candidates_before_filter = len(raw_candidates)
        candidates = filter_passages(raw_candidates, filters)
        candidates = deduplicate_passages(candidates)
        filtered_out_count = candidates_before_filter - len(candidates)

        reranker_latency = 0.0
        if rerank:
            if self.reranker is None:
                raise RuntimeError("rerank=True but no reranker was configured")
            candidates = self.reranker.rerank(query, candidates, top_k=candidate_k)
            if candidates:
                # The reranker currently annotates each candidate with the
                # same batch-level latency; read it once rather than summing.
                reranker_latency = float(
                    candidates[0].get("reranker_latency_seconds", 0.0) or 0.0
                )

        insufficient_evidence = not bool(candidates)
        if minimum_reranker_score is not None:
            candidates, insufficient_evidence = apply_evidence_threshold(
                candidates,
                minimum_score=minimum_reranker_score,
                score_field="reranker_score",
            )

        if candidates:
            candidates = apply_jurisdiction_priority(
                candidates,
                preferred_country=self.preferred_country,
                boost=self.jurisdiction_boost,
                score_field="score",
            )

        selected = candidates[:top_k]

        if expand_context and selected:
            selected_ids = {str(item["chunk_id"]) for item in selected}
            adjacent_by_id: dict[str, dict[str, Any]] = {}

            for parent in selected:
                extraction_id = parent.get("extraction_id")
                section_id = parent.get("section_id")
                ordinal = parent.get("ordinal")
                if extraction_id is None or section_id is None or ordinal is None:
                    continue
                try:
                    ordinal = int(ordinal)
                except (TypeError, ValueError):
                    continue

                for neighbor_ordinal in (ordinal - 1, ordinal + 1):
                    neighbor = self.corpus_by_stream_ordinal.get(
                        (extraction_id, neighbor_ordinal)
                    )
                    if neighbor is None or neighbor.get("section_id") != section_id:
                        continue
                    neighbor_id = str(neighbor.get("chunk_id"))
                    if neighbor_id == "None" or neighbor_id in selected_ids:
                        continue
                    adjacent_by_id[neighbor_id] = dict(neighbor)
                    adjacent_by_id[neighbor_id]["context_parent_chunk_id"] = parent["chunk_id"]

            adjacent = filter_passages(adjacent_by_id.values(), filters)
            if adjacent:
                scored_neighbors = self.reranker.rerank(
                    query, adjacent, top_k=len(adjacent)
                )
                accepted_neighbors = [
                    item for item in scored_neighbors
                    if item.get("reranker_score") is not None
                    and float(item["reranker_score"]) >= minimum_reranker_score
                ]
                for neighbor in accepted_neighbors:
                    neighbor["context_only"] = True
                    selected.append(neighbor)
                    selected_ids.add(str(neighbor["chunk_id"]))

        for rank, item in enumerate(selected, start=1):
            item["rank"] = rank

        return {
            "query": query,
            "mode": mode,
            "research_only": True,
            "evidence_status": "insufficient" if insufficient_evidence else "retrieved",
            "candidate_count": len(candidates),
            "candidates_before_filter": candidates_before_filter,
            "filtered_out_count": filtered_out_count,
            "results": selected,
            "reranker_latency_seconds": reranker_latency,
            "configuration": {
                "bm25_k1": self.bm25.k1,
                "bm25_b": self.bm25.b,
                "rrf_k": self.rrf_k,
                "preferred_country": self.preferred_country,
                "jurisdiction_boost": self.jurisdiction_boost,
                "exclude_reference_sections": filters.exclude_reference_sections,
                "exclude_contents_sections": filters.exclude_contents_sections,
                "reranker_model": getattr(self.reranker, "model_name", None) if rerank else None,
            },
        }
