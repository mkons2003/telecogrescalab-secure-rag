"""Qdrant pre-filter built from PostgreSQL tag grants (INV-1).

An empty grant must never become an omitted filter: Qdrant would then
traverse the whole collection. Callers raise before they get here.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


class MissingTagFilterError(ValueError):
    """Search was asked to run without an RBAC pre-filter."""


def tag_filter(allowed_tags: Sequence[str]) -> Any:
    """Return a Qdrant filter that keeps only the granted tags."""
    tags = [tag for tag in allowed_tags if tag]
    if not tags:
        raise MissingTagFilterError(
            "Refusing to search Qdrant without a tag filter (INV-1)."
        )
    from qdrant_client import models

    return models.Filter(
        must=[
            models.FieldCondition(
                key="tag",
                match=models.MatchAny(any=list(tags)),
            )
        ]
    )
