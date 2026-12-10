"""Initial reproducible retrieval settings; tune on development data only."""

BM25_K1 = 1.5
BM25_B = 0.75
RRF_K = 60
DEFAULT_TOP_K = 5
DEFAULT_CANDIDATE_K = 50
DENSE_CANDIDATE_MULTIPLIER = 10
PREFERRED_COUNTRY = "DZ"
JURISDICTION_BOOST = 0.03
RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"
RERANKER_DEVICE = "cpu"
