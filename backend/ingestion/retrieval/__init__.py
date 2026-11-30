"""Two-stage retrieval: hybrid search, then a local cross-encoder."""

from ingestion.retrieval.hybrid import CANDIDATE_LIMIT, search
from ingestion.retrieval.rerank import RERANK_MODEL, RERANK_TOP_K, rerank
from ingestion.retrieval.sparse import encode
from ingestion.retrieval.filter import MissingTagFilterError, tag_filter

__all__ = [
    "CANDIDATE_LIMIT",
    "MissingTagFilterError",
    "RERANK_MODEL",
    "RERANK_TOP_K",
    "encode",
    "rerank",
    "search",
    "tag_filter",
]
