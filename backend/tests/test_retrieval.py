"""Chunk prefixes, sparse overlap, hybrid fusion, and local rerank ordering."""

from __future__ import annotations

import pytest

from ingestion.chunking import chunk_blocks, contextualize
from ingestion.embedding import DETERMINISTIC_MODEL, build_embedder
from ingestion.loading import ids
from ingestion.loading import qdrant_index as vectors
from ingestion.retrieval.hybrid import search
from ingestion.retrieval.rerank import rerank
from ingestion.retrieval.sparse import encode


def counter(text: str) -> int:
    return max(1, len(text) // 4)


def test_text_chunks_carry_the_document_name() -> None:
    chunks = chunk_blocks(
        [{"order": 0, "text": "Acta breu.", "locator": {"page": 1}}],
        max_tokens=50,
        overlap_tokens=0,
        count_tokens=counter,
        document_name="Acta.pdf",
    )
    assert chunks[0].text == "[Document: Acta.pdf] Acta breu."


def test_sheet_rows_stay_one_line_and_are_not_double_prefixed() -> None:
    chunks = chunk_blocks(
        [
            {
                "order": 0,
                "text": (
                    "[Pestanya: Menú] Plat: arròs\n"
                    "[Pestanya: Menú] Plat: fideuà"
                ),
                "locator": {"sheet": "Menú"},
            }
        ],
        max_tokens=80,
        overlap_tokens=0,
        count_tokens=counter,
        document_name="Foodtrucks.xlsx",
    )
    assert len(chunks) == 2
    assert chunks[0].text.startswith("[Document: Foodtrucks.xlsx] [Pestanya: Menú] ")
    assert chunks[0].text.count("[Pestanya:") == 1
    assert "arròs" in chunks[0].text
    assert "fideuà" in chunks[1].text


def test_contextualize_without_a_sheet_omits_the_tab_marker() -> None:
    assert contextualize("hola", "notes.txt") == "[Document: notes.txt] hola"


def test_sparse_overlap_keeps_an_exact_name() -> None:
    query = encode("Top Raices")
    hit = encode("El concert de Top Raices va omplir la sala")
    miss = encode("Un altre grup va tocar al festival")
    assert set(query.indices) & set(hit.indices)
    assert not (set(query.indices) & set(miss.indices))


def test_dense_only_collection_is_refused(qdrant) -> None:
    from qdrant_client import models

    qdrant.create_collection(
        collection_name="chunks",
        vectors_config=models.VectorParams(size=8, distance=models.Distance.COSINE),
    )
    with pytest.raises(vectors.VectorStoreError, match="dense vector only"):
        vectors.ensure_collection(qdrant, "chunks", 8)


def test_hybrid_search_ranks_the_exact_name_first(qdrant) -> None:
    """Same dense vector for both points, so only the sparse channel can decide."""
    vectors.ensure_collection(qdrant, "chunks", 8)
    document = "aaaaaaaa-aaaa-5aaa-8aaa-aaaaaaaaaaaa"
    dense = build_embedder(DETERMINISTIC_MODEL, dimensions=8).embed(["festa"])[0]
    texts = (
        "Un altre grup actua a la festa major",
        "El grup Top Raices actua a la festa",
    )
    vectors.upsert_points(
        qdrant,
        "chunks",
        [
            vectors.VectorPoint(
                point_id=str(ids.point_id(document, index)),
                vector=list(dense),
                sparse=encode(text),
                payload={
                    "chunk_id": f"c{index}",
                    "document_id": document,
                    "chunk_index": index,
                    "tag": "internal",
                    "source_type": "google_drive",
                },
            )
            for index, text in enumerate(texts)
        ],
    )

    hits = search(qdrant, "chunks", list(dense), encode("Top Raices"), limit=2)
    assert hits
    assert hits[0].payload["chunk_id"] == "c1"


def test_rerank_keeps_the_top_n_by_injected_score() -> None:
    passages = [
        {"text": "no match", "score": 0.9},
        {"text": "Top Raices", "score": 0.1},
        {"text": "other", "score": 0.5},
    ]
    chosen = rerank(
        "Top Raices",
        passages,
        top_n=2,
        score_fn=lambda _query, text: 1.0 if "Raices" in text else 0.0,
    )
    assert [item["text"] for item in chosen] == ["Top Raices", "no match"]
    assert chosen[0]["rerank_score"] == 1.0
