"""Optional multilingual cross-encoder reranker using Transformers directly."""

from __future__ import annotations

from time import perf_counter
from typing import Any, Mapping, Sequence


class CrossEncoderReranker:
    """Rerank a small candidate set with a multilingual cross-encoder.

    The default model is multilingual BGE reranker v2 M3. Model loading is
    lazy/explicit because it is substantially larger than E5-small. Scores are
    raw model logits, not calibrated probabilities. Calibrate any evidence
    threshold using a held-out, source-grounded development benchmark.
    """

    def __init__(
        self,
        model_name: str = "BAAI/bge-reranker-v2-m3",
        *,
        device: str = "cpu",
        local_files_only: bool = False,
        max_length: int = 512,
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.local_files_only = local_files_only
        self.max_length = max_length
        self._tokenizer = None
        self._model = None
        self.load_seconds = 0.0

    def _load(self) -> None:
        if self._model is not None:
            return
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        start = perf_counter()
        self._tokenizer = AutoTokenizer.from_pretrained(
            self.model_name, local_files_only=self.local_files_only
        )
        self._model = AutoModelForSequenceClassification.from_pretrained(
            self.model_name, local_files_only=self.local_files_only
        )
        self._model.to(self.device)
        self._model.eval()
        self._torch = torch
        self.load_seconds = perf_counter() - start

    def rerank(
        self,
        query: str,
        passages: Sequence[Mapping[str, Any]],
        *,
        top_k: int | None = None,
        batch_size: int = 8,
    ) -> list[dict[str, Any]]:
        if not query or not query.strip():
            return []
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        if not passages:
            return []
        self._load()

        candidates = list(passages)
        scores: list[float] = []
        start = perf_counter()
        for offset in range(0, len(candidates), batch_size):
            batch = candidates[offset:offset + batch_size]
            texts = [str(item.get("retrieval_text", "")) for item in batch]
            encoded = self._tokenizer(
                [query] * len(texts),
                texts,
                padding=True,
                truncation="only_second",
                max_length=self.max_length,
                return_tensors="pt",
            )
            encoded = {key: value.to(self.device) for key, value in encoded.items()}
            with self._torch.inference_mode():
                logits = self._model(**encoded).logits
            if logits.ndim == 2 and logits.shape[-1] > 1:
                batch_scores = logits[:, -1]
            else:
                batch_scores = logits.reshape(-1)
            scores.extend(float(value) for value in batch_scores.detach().cpu().tolist())

        elapsed = perf_counter() - start
        rows = []
        for item, score in zip(candidates, scores):
            row = dict(item)
            row["reranker_score"] = score
            row["reranker_model"] = self.model_name
            row["reranker_latency_seconds"] = elapsed
            rows.append(row)
        rows.sort(key=lambda row: (-row["reranker_score"], str(row.get("chunk_id", ""))))
        for rank, row in enumerate(rows[:top_k], start=1):
            row["rank"] = rank
            row["retrieval_method"] = "cross_encoder_reranked"
            row["score"] = row["reranker_score"]
        return rows if top_k is None else rows[:top_k]
