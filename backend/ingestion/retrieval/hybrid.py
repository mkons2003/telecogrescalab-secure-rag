"""First-stage retrieval: dense cosine plus sparse BM25, fused with RRF.

Qdrant runs both searches and fuses them with reciprocal rank fusion, so a
chunk that is only lexically exact and a chunk that is only semantically close
can both survive into the candidate set. The cross-encoder in `rerank.py`
then picks the few chunks the generator actually sees.
"""

from __future__ import annotations

import logging
from typing import Any

from ingestion.retrieval.sparse import SparseVector

logger = logging.getLogger(__name__)

CANDIDATE_LIMIT = 50

DENSE_VECTOR = "dense"
SPARSE_VECTOR = "bm25"


def search(
    client: Any,
    collection: str,
    dense: list[float],
    sparse: SparseVector,
    *,
    limit: int = CANDIDATE_LIMIT,
    query_filter: Any = None,
) -> list[Any]:
    """Return up to `limit` fused hits, each with payload and an RRF score."""
    from qdrant_client import models

    prefetch = [
        models.Prefetch(query=dense, using=DENSE_VECTOR, limit=limit, filter=query_filter)
    ]
    if sparse.indices:
        prefetch.append(
            models.Prefetch(
                query=models.SparseVector(
                    indices=list(sparse.indices), values=list(sparse.values)
                ),
                using=SPARSE_VECTOR,
                limit=limit,
                filter=query_filter,
            )
        )
    else:
        logger.debug("Query has no lexical tokens; dense prefetch only.")

    result = client.query_points(
        collection_name=collection,
        prefetch=prefetch,
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=limit,
        with_payload=True,
    )
    return list(result.points)
