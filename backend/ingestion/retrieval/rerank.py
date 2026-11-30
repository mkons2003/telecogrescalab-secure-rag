"""Local cross-encoder rerank of the hybrid candidate set.

FlashRank runs a small ONNX model on CPU. The first call downloads it; every
later call is local. Nothing is sent to a paid API. The model is loaded once
per process.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

logger = logging.getLogger(__name__)

RERANK_MODEL = "ms-marco-MiniLM-L-12-v2"
RERANK_TOP_K = 10
_rankers: dict[str, Any] = {}


class RerankError(RuntimeError):
    """The local reranker could not score the candidates."""


def rerank(
    query: str,
    passages: Sequence[dict[str, Any]],
    *,
    top_n: int = RERANK_TOP_K,
    score_fn: Any = None,
    model: str | None = None,
) -> list[dict[str, Any]]:
    """Return up to `top_n` passages, highest cross-encoder score first.

    Each input needs a `text` field. The returned dicts are copies with
    `rerank_score` added. An empty candidate list stays empty.

    `score_fn(query, text) -> float` replaces the ONNX model. Tests use it so
    they do not download the ranker; production leaves it unset.
    """
    if top_n <= 0:
        raise ValueError("top_n must be positive")
    if not passages:
        return []

    if score_fn is None:
        scored = _score(query, passages, model or RERANK_MODEL)
    else:
        scored = []
        for passage in passages:
            copy = dict(passage)
            copy["rerank_score"] = float(score_fn(query, str(copy.get("text") or "")))
            scored.append(copy)
    scored.sort(key=lambda item: item["rerank_score"], reverse=True)
    return scored[:top_n]


def _score(query: str, passages: Sequence[dict[str, Any]], model: str) -> list[dict[str, Any]]:
    try:
        from flashrank import RerankRequest
    except ImportError as exc:
        raise RerankError(
            "flashrank is not installed. Install backend/requirements.txt "
            "to rerank locally without an extra API."
        ) from exc

    request = RerankRequest(
        query=query,
        passages=[
            {"id": index, "text": str(passage.get("text") or "")}
            for index, passage in enumerate(passages)
        ],
    )
    try:
        ranked = _model(model).rerank(request)
    except Exception as exc:  # noqa: BLE001 - the library raises its own types
        raise RerankError(f"Local reranker failed: {exc}") from exc

    by_id = {index: dict(passage) for index, passage in enumerate(passages)}
    ordered: list[dict[str, Any]] = []
    for item in ranked:
        index = int(item["id"])
        copy = by_id[index]
        copy["rerank_score"] = float(item["score"])
        ordered.append(copy)
    return ordered


def _model(name: str) -> Any:
    if name not in _rankers:
        from flashrank import Ranker

        logger.info("Loading local reranker %s.", name)
        _rankers[name] = Ranker(model_name=name)
    return _rankers[name]
