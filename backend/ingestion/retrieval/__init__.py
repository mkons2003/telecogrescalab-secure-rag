"""Two-stage retrieval: hybrid search, then a local cross-encoder."""

from ingestion.retrieval.filter import MissingTagFilterError, tag_filter
from ingestion.retrieval.hybrid import CANDIDATE_LIMIT, search
from ingestion.retrieval.rerank import RERANK_MODEL, RERANK_TOP_K, rerank
from ingestion.retrieval.sparse import encode

__all__ = [
    "CANDIDATE_LIMIT",
    "RERANK_MODEL",
    "RERANK_TOP_K",
    "MissingTagFilterError",
    "encode",
    "rerank",
    "search",
    "tag_filter",
]
