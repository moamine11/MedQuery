"""Unit tests for routing existing retrieval components through the R1 adapter."""

from retrieval.corpus import load_research_corpus
from retrieval.dense import DenseRetriever
from retrieval.filters import RetrievalFilters


class FakeR1Adapter:
    """Small fake for testing adapter routing without Docker or corpus data."""

    is_r1_adapter = True

    def __init__(self):
        self.corpus_calls = 0
        self.dense_calls = []

    def load_research_corpus(self):
        self.corpus_calls += 1
        return [
            {
                "chunk_id": "r1-test-001",
                "language_tag": "fr",
                "retrieval_text": "Exemple de passage de recherche suffisamment descriptif.",
                "title": "Guide de test",
                "temporary": False,
                "spans": [],
            }
        ]

    def dense_search(
        self,
        query_vector,
        *,
        top_k=10,
        candidate_pool=None,
        languages=(),
        exclude_educational=True,
    ):
        self.dense_calls.append(
            {
                "dimensions": len(query_vector),
                "top_k": top_k,
                "candidate_pool": candidate_pool,
                "languages": tuple(languages),
                "exclude_educational": exclude_educational,
            }
        )
        return [
            {
                "chunk_id": "r1-test-001",
                "language_tag": "fr",
                "retrieval_text": "Exemple de passage de recherche suffisamment descriptif.",
                "title": "Guide de test",
                "temporary": False,
                "spans": [],
                "cosine_similarity": 0.82,
                "score": 0.82,
            }
        ]


class FakeEncoder:
    """Avoid loading Hugging Face weights in unit tests."""

    def encode_queries(self, queries, *, batch_size=1):
        assert queries == ["question de test"]
        assert batch_size == 1
        return [[0.01] * 384], [4]


def test_corpus_loader_delegates_to_r1_adapter():
    adapter = FakeR1Adapter()

    corpus = load_research_corpus(adapter, allow_research_only=True)

    assert adapter.corpus_calls == 1
    assert len(corpus) == 1
    assert corpus[0]["chunk_id"] == "r1-test-001"


def test_dense_retriever_uses_precomputed_r1_vectors():
    adapter = FakeR1Adapter()
    retriever = DenseRetriever(adapter, encoder=FakeEncoder())

    results = retriever.search(
        "question de test",
        top_k=1,
        candidate_pool=25,
        filters=RetrievalFilters(languages=("fr",)),
        allow_research_only=True,
    )

    assert len(results) == 1
    assert results[0]["chunk_id"] == "r1-test-001"
    assert results[0]["retrieval_method"] == "dense"
    assert results[0]["dense_score"] == 0.82
    assert adapter.dense_calls == [
        {
            "dimensions": 384,
            "top_k": 1,
            "candidate_pool": 25,
            "languages": ("fr",),
            "exclude_educational": True,
        }
    ]


def test_dense_retrieval_still_requires_research_only_flag():
    adapter = FakeR1Adapter()
    retriever = DenseRetriever(adapter, encoder=FakeEncoder())

    try:
        retriever.search("question de test")
    except PermissionError:
        pass
    else:
        raise AssertionError(
            "R1 dense retrieval must remain explicitly research-only"
        )

    assert adapter.dense_calls == []


def test_corpus_loader_still_requires_research_only_flag():
    adapter = FakeR1Adapter()

    try:
        load_research_corpus(adapter)
    except PermissionError:
        pass
    else:
        raise AssertionError(
            "R1 corpus loading must remain explicitly research-only"
        )

    assert adapter.corpus_calls == 0
