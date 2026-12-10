"""MedQuery information-retrieval components.

Heavy repository/database integrations are imported lazily so that BM25,
RRF, filters, and metric tests can run without importing PyTorch or DB modules.
"""

from .bm25 import BM25Index
from .filters import RetrievalFilters, filter_passages
from .fusion import reciprocal_rank_fusion

__all__ = [
    "BM25Index",
    "RetrievalFilters",
    "filter_passages",
    "reciprocal_rank_fusion",
    "RetrievalPipeline",
]


def __getattr__(name):
    if name == "RetrievalPipeline":
        from .pipeline import RetrievalPipeline
        return RetrievalPipeline
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
