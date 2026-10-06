"""Loader tests that need no external services.

Qdrant runs in its local in-process mode, so the vector assertions exercise the
real client and real filter evaluation rather than a stand-in. MinIO is faked,
because only four S3 calls are used and boto3's own behaviour is not what needs
proving here. PostgreSQL is covered separately in
`test_loading_integration.py`, which skips unless a database is reachable.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import RAW_BYTES

from ingestion.chunking import chunk_blocks
from ingestion.embedding import DETERMINISTIC_MODEL, build_embedder
from ingestion.loading import ids, minio_store
from ingestion.loading import qdrant_index as vectors
from ingestion.loading.artifacts import ArtifactError, read_artifacts, verify_raw
from ingestion.loading.tags import TagRuleError, build_policy, parse_tag_rules
from ingestion.retrieval.filter import MissingTagFilterError, tag_filter


def counter(text: str) -> int:
    """Deterministic token count, so chunk boundaries are predictable."""
    return max(1, len(text) // 4)


# ── Chunking ─────────────────────────────────────────────────────────────


def test_chunks_keep_whole_blocks_and_their_locators() -> None:
    blocks = [
        {"order": 0, "text": "Punt 1", "heading": "Punt 1", "locator": {"page": 1}},
        {"order": 1, "text": "A" * 40, "heading": "Punt 1", "locator": {"page": 1}},
        {"order": 2, "text": "B" * 40, "heading": "Punt 2", "locator": {"page": 2}},
    ]
    chunks = chunk_blocks(blocks, max_tokens=20, overlap_tokens=0, count_tokens=counter)

    assert [chunk.index for chunk in chunks] == list(range(len(chunks)))
    for chunk in chunks:
        # One locator per block covered, so a citation can name every origin.
        assert len(chunk.locators) == len(chunk.block_orders)
        assert all("page" in locator for locator in chunk.locators)
    # No block is dropped and none is duplicated.
    covered = [order for chunk in chunks for order in chunk.block_orders]
    assert sorted(set(covered)) == [0, 1, 2]


def test_blank_blocks_are_dropped() -> None:
    blocks = [
        {"order": 0, "text": "   ", "locator": {"page": 1}},
        {"order": 1, "text": "real text", "locator": {"page": 2}},
    ]
    chunks = chunk_blocks(blocks, max_tokens=50, overlap_tokens=0, count_tokens=counter)
    assert len(chunks) == 1
    assert chunks[0].block_orders == (1,)


def test_oversized_block_is_split_but_keeps_its_locator() -> None:
    blocks = [{"order": 7, "text": "word " * 400, "locator": {"page": 3}}]
    chunks = chunk_blocks(blocks, max_tokens=30, overlap_tokens=0, count_tokens=counter)

    assert len(chunks) > 1
    for position, chunk in enumerate(chunks):
        (locator,) = chunk.locators
        assert locator["page"] == 3
        assert locator["part"] == position
        assert locator["part_count"] == len(chunks)


def test_chunking_terminates_when_overlap_cannot_shrink() -> None:
    """A block-sized overlap must never re-emit the same chunk forever."""
    blocks = [
        {"order": index, "text": "C" * 36, "locator": {"paragraph": index}}
        for index in range(6)
    ]
    chunks = chunk_blocks(blocks, max_tokens=10, overlap_tokens=9, count_tokens=counter)
    assert len(chunks) == 6


def test_overlap_repeats_a_trailing_block() -> None:
    blocks = [
        {"order": 0, "text": "A" * 32, "locator": {"paragraph": 0}},
        {"order": 1, "text": "B" * 8, "locator": {"paragraph": 1}},
        {"order": 2, "text": "C" * 32, "locator": {"paragraph": 2}},
    ]
    chunks = chunk_blocks(blocks, max_tokens=12, overlap_tokens=4, count_tokens=counter)
    assert chunks[0].block_orders == (0, 1)
    assert chunks[1].block_orders == (1, 2)


def test_invalid_chunk_budget_is_rejected() -> None:
    with pytest.raises(ValueError):
        chunk_blocks([], max_tokens=10, overlap_tokens=10, count_tokens=counter)


# ── Tag policy ───────────────────────────────────────────────────────────


def test_unmatched_folder_falls_back_to_the_restrictive_default() -> None:
    policy = build_policy(default_tag="restricted", rules="actes=internal")
    assert policy.resolve("marti/fotos") == "restricted"


def test_folder_rule_matches_any_segment_case_insensitively() -> None:
    policy = build_policy(default_tag="restricted", rules="Actes=internal")
    assert policy.resolve("marti/ACTES/2026") == "internal"


def test_first_matching_rule_wins() -> None:
    policy = build_policy(default_tag="restricted", rules="actes=internal,marti=public")
    assert policy.resolve("marti/actes") == "internal"


def test_explicit_override_beats_rules() -> None:
    policy = build_policy(
        default_tag="restricted", rules="actes=public", override="internal"
    )
    assert policy.resolve("marti/actes") == "internal"


def test_malformed_rule_is_rejected_rather_than_ignored() -> None:
    with pytest.raises(TagRuleError):
        parse_tag_rules("actes")


def test_empty_tag_filter_is_refused() -> None:
    with pytest.raises(MissingTagFilterError):
        tag_filter(())


# ── Identifiers ──────────────────────────────────────────────────────────


def test_ids_are_stable_and_distinct() -> None:
    document = "3f2504e0-4f89-11d3-9a0c-0305e82c3301"
    assert ids.chunk_id(document, 0) == ids.chunk_id(document, 0)
    assert ids.point_id(document, 0) == ids.point_id(document, 0)
    # A leaked point id must not double as a chunk handle.
    assert ids.chunk_id(document, 0) != ids.point_id(document, 0)
    assert ids.chunk_id(document, 0) != ids.chunk_id(document, 1)


# ── MinIO keys and skip-if-present ───────────────────────────────────────


def test_object_key_is_content_addressed() -> None:
    key = minio_store.object_key(
        source_type="google_drive", sha256="ab" * 32, filename="Acta Març.pdf"
    )
    assert key == f"google_drive/ab/{'ab' * 32}/Acta Març.pdf"
    # Same content, same key: that is what makes storing idempotent.
    assert key == minio_store.object_key(
        source_type="google_drive", sha256="ab" * 32, filename="Acta Març.pdf"
    )


def test_key_cannot_escape_its_prefix() -> None:
    key = minio_store.object_key(
        source_type="google_drive", sha256="cd" * 32, filename="../../etc/passwd"
    )
    assert key.startswith(f"google_drive/cd/{'cd' * 32}/")
    assert "/" not in key.rsplit("/", 1)[1]


def test_second_store_of_identical_bytes_uploads_nothing(
    tmp_path: Path, raw_store, fake_s3
) -> None:
    path = tmp_path / "acta.pdf"
    path.write_bytes(RAW_BYTES)
    key = "google_drive/aa/" + "a" * 64 + "/acta.pdf"

    assert raw_store.put_if_absent(key, path, content_type="application/pdf") is True
    assert raw_store.put_if_absent(key, path, content_type="application/pdf") is False
    assert fake_s3.put_calls == 1
    assert fake_s3.objects[key] == RAW_BYTES


def test_non_ascii_metadata_is_dropped_not_sent(
    tmp_path: Path, raw_store, fake_s3
) -> None:
    """S3 metadata must be ASCII; a Catalan filename would break the request."""
    path = tmp_path / "a.pdf"
    path.write_bytes(RAW_BYTES)

    raw_store.put_if_absent(
        "k",
        path,
        content_type="application/pdf",
        metadata={"drive-file-id": "abc", "filename": "Acta Març.pdf"},
    )
    assert fake_s3.last_metadata == {"drive-file-id": "abc"}


# ── Artifact reading ─────────────────────────────────────────────────────


def test_artifacts_are_read_with_blocks_and_raw_path(
    tmp_path: Path, write_artifacts
) -> None:
    write_artifacts(tmp_path)

    (artifact,) = list(read_artifacts(tmp_path))
    assert artifact.external_id == "d-1"
    assert artifact.folder_path == "marti/actes"
    assert artifact.mime_type == "application/pdf"
    assert len(artifact.blocks) == 1
    assert verify_raw(artifact).name == "d-1__Acta 2026-01.pdf"


def test_raw_file_that_does_not_match_its_hash_is_refused(
    tmp_path: Path, write_artifacts
) -> None:
    """The hash is the identity the bytes are stored under; a mismatch is fatal."""
    write_artifacts(tmp_path, sha256="0" * 64, raw=b"different bytes")
    (artifact,) = list(read_artifacts(tmp_path))
    with pytest.raises(ArtifactError, match="refusing to store mismatched bytes"):
        verify_raw(artifact)


def test_missing_raw_file_is_reported(tmp_path: Path, write_artifacts) -> None:
    write_artifacts(tmp_path, sha256="0" * 64, raw=None)
    (artifact,) = list(read_artifacts(tmp_path))
    with pytest.raises(ArtifactError, match="No raw file"):
        verify_raw(artifact)


def test_stale_extracted_file_is_detected(tmp_path: Path, write_artifacts) -> None:
    write_artifacts(tmp_path, sha256="1" * 64)
    stale = json.loads((tmp_path / "extracted" / "d-1.json").read_text())
    stale["source"]["sha256"] = "2" * 64
    (tmp_path / "extracted" / "d-1.json").write_text(json.dumps(stale))

    with pytest.raises(ArtifactError, match="artifact directory is stale"):
        list(read_artifacts(tmp_path))


def test_missing_manifest_points_at_the_ingestion_script(tmp_path: Path) -> None:
    with pytest.raises(ArtifactError, match="test_gdrive_ingestion.py"):
        list(read_artifacts(tmp_path))


# ── Embedding ────────────────────────────────────────────────────────────


def test_deterministic_embedder_is_reproducible_and_normalized() -> None:
    embedder = build_embedder(DETERMINISTIC_MODEL, dimensions=64)
    first, second = embedder.embed(["acta", "acta"])

    assert first == second
    assert len(first) == 64
    assert abs(sum(value * value for value in first) - 1.0) < 1e-9
    assert embedder.embed(["altre"])[0] != first


def test_real_model_without_a_key_explains_the_offline_option() -> None:
    from ingestion.embedding import EmbeddingError

    with pytest.raises(EmbeddingError, match=DETERMINISTIC_MODEL):
        build_embedder("text-embedding-3-small", api_key="")


# ── Qdrant, in local mode ────────────────────────────────────────────────


def points_for(document_id: str, count: int, *, tag: str, dims: int = 8):
    embedder = build_embedder(DETERMINISTIC_MODEL, dimensions=dims)
    return [
        vectors.VectorPoint(
            point_id=str(ids.point_id(document_id, index)),
            vector=embedder.embed([f"{document_id}:{index}"])[0],
            payload={
                "document_id": document_id,
                "chunk_index": index,
                "tag": tag,
                "source_type": "google_drive",
            },
        )
        for index in range(count)
    ]


def test_collection_is_created_once_and_reused(qdrant) -> None:
    vectors.ensure_collection(qdrant, "chunks", 8)
    vectors.ensure_collection(qdrant, "chunks", 8)
    assert [c.name for c in qdrant.get_collections().collections] == ["chunks"]


def test_dimension_change_is_refused_not_silently_recreated(qdrant) -> None:
    vectors.ensure_collection(qdrant, "chunks", 8)
    with pytest.raises(vectors.VectorStoreError, match="not comparable"):
        vectors.ensure_collection(qdrant, "chunks", 16)


def test_unreachable_store_is_not_read_as_a_missing_collection() -> None:
    """An outage must be reported as one, not as "the collection isn't there yet".

    Treating a refused connection as absence sends the run on to
    `create_collection`, which fails again deep inside the client library and
    reports something unrelated to the actual problem.
    """

    class Unreachable:
        def get_collection(self, **_: object):
            raise ConnectionError("[Errno 111] Connection refused")

    with pytest.raises(vectors.VectorStoreError, match="Cannot reach the vector store"):
        vectors.ensure_collection(Unreachable(), "chunks", 8)


def test_reupsert_replaces_points_instead_of_duplicating(qdrant) -> None:
    vectors.ensure_collection(qdrant, "chunks", 8)
    document = "11111111-1111-5111-8111-111111111111"

    vectors.upsert_points(qdrant, "chunks", points_for(document, 3, tag="internal"))
    vectors.upsert_points(qdrant, "chunks", points_for(document, 3, tag="internal"))

    assert vectors.count_document_points(qdrant, "chunks", document) == 3


def test_shrinking_document_loses_its_stale_tail(qdrant) -> None:
    """A re-extraction yielding fewer chunks must not leave the old tail live."""
    vectors.ensure_collection(qdrant, "chunks", 8)
    document = "22222222-2222-5222-8222-222222222222"

    vectors.upsert_points(qdrant, "chunks", points_for(document, 5, tag="internal"))
    assert vectors.count_document_points(qdrant, "chunks", document) == 5

    shorter = points_for(document, 2, tag="internal")
    vectors.upsert_points(qdrant, "chunks", shorter)
    vectors.delete_points_beyond(qdrant, "chunks", document, len(shorter))

    assert vectors.count_document_points(qdrant, "chunks", document) == 2


def test_tag_filter_excludes_other_tags(qdrant) -> None:
    """The payload must support the pre-filter every search depends on (INV-1)."""
    from qdrant_client import models

    vectors.ensure_collection(qdrant, "chunks", 8)
    vectors.upsert_points(
        qdrant,
        "chunks",
        points_for("33333333-3333-5333-8333-333333333333", 2, tag="internal"),
    )
    vectors.upsert_points(
        qdrant,
        "chunks",
        points_for("44444444-4444-5444-8444-444444444444", 2, tag="restricted"),
    )

    embedder = build_embedder(DETERMINISTIC_MODEL, dimensions=8)
    hits = qdrant.query_points(
        collection_name="chunks",
        query=embedder.embed(["pressupost"])[0],
        using=vectors.DENSE_VECTOR,
        query_filter=models.Filter(
            must=[
                models.FieldCondition(
                    key="tag", match=models.MatchAny(any=["internal"])
                )
            ]
        ),
        limit=10,
    ).points

    assert hits, "filtered search returned nothing"
    assert {hit.payload["tag"] for hit in hits} == {"internal"}


class _RecordingUpsert:
    """Stand-in that records batch sizes instead of talking to Qdrant."""

    def __init__(self, *, fail_above: int | None = None, fail_times: int = 0) -> None:
        self.calls: list[int] = []
        self.fail_above = fail_above
        self.fail_times = fail_times

    def upsert(self, collection_name: str, points, wait: bool = True) -> None:
        count = len(points)
        if self.fail_above is not None and count > self.fail_above:
            raise RuntimeError(
                "Payload error: JSON payload is larger than allowed (limit: 33554432 bytes)"
            )
        if self.fail_times > 0:
            self.fail_times -= 1
            raise ConnectionError("connection reset")
        self.calls.append(count)


def test_upsert_never_sends_more_points_than_the_batch_size() -> None:
    client = _RecordingUpsert()
    document = "55555555-5555-5555-8555-555555555555"
    vectors.upsert_points(client, "chunks", points_for(document, 250, tag="internal"), batch_size=100)
    assert client.calls == [100, 100, 50]


def test_oversized_payload_is_split_and_retried() -> None:
    client = _RecordingUpsert(fail_above=10)
    document = "66666666-6666-5666-8666-666666666666"
    vectors.upsert_points(client, "chunks", points_for(document, 25, tag="internal"), batch_size=25)
    assert sum(client.calls) == 25
    assert all(size <= 10 for size in client.calls)


def test_transient_upsert_failure_is_retried() -> None:
    client = _RecordingUpsert(fail_times=1)
    document = "77777777-7777-5777-8777-777777777777"
    vectors.upsert_points(client, "chunks", points_for(document, 3, tag="internal"), batch_size=10)
    assert client.calls == [3]
