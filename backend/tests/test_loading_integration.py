"""Loader tests against a real PostgreSQL server and a real Qdrant client.

The idempotency claims are about what happens *across* the three stores, so they
cannot be proved with a stubbed database: the partial unique index, the
`ON CONFLICT` target that has to match it, and the `vectors_indexed_at` marker
are all server behaviour.

The whole module skips when no server is reachable, so the suite stays runnable
without one. In CI (`CI=true`), or when `LOADER_TEST_DSN` is set, an unreachable
server is a failure instead. To run it:

    pg_ctlcluster 16 main start
    createdb ... && LOADER_TEST_DSN=postgresql://user:pass@127.0.0.1/db pytest

Each run builds its own schema from `db/init/*.sql` and drops it afterwards, so
the migrations themselves are exercised rather than a hand-written copy of them.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

from ingestion.chunking import chunk_blocks
from ingestion.embedding import DETERMINISTIC_MODEL, EmbeddingError, build_embedder
from ingestion.loading import postgres_registry
from ingestion.loading import qdrant_index as vectors
from ingestion.loading.artifacts import read_artifacts
from ingestion.loading.pipeline import LoadContext, LoadReport, load_document
from ingestion.loading.postgres_registry import RegistryError
from ingestion.loading.tags import build_policy

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "init"
COLLECTION = "chunks"
DIMENSIONS = 16


def _dsn() -> str:
    if dsn := os.environ.get("LOADER_TEST_DSN"):
        return dsn
    user = os.environ.get("POSTGRES_USER", "app_user")
    password = os.environ.get("PG_PASSWORD", "")
    host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
    port = os.environ.get("POSTGRES_PORT", "5432")
    database = os.environ.get("POSTGRES_DB", "telecogrescalab")
    return f"postgresql://{user}:{password}@{host}:{port}/{database}"


def _database_required() -> bool:
    """True in CI, or when a test database was named explicitly."""
    in_ci = os.environ.get("CI", "").casefold() == "true"
    return in_ci or bool(os.environ.get("LOADER_TEST_DSN"))


@pytest.fixture(scope="module")
def conn():
    try:
        import psycopg

        connection = psycopg.connect(_dsn(), connect_timeout=3)
    except Exception as exc:  # noqa: BLE001 - absence of a server is a local skip
        reason = f"No PostgreSQL server for the loader tests: {exc}"
        if _database_required():
            pytest.fail(reason, pytrace=False)
        pytest.skip(reason)

    schema = f"loader_test_{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cur:
        cur.execute(f'CREATE SCHEMA "{schema}"')
        cur.execute(f'SET search_path TO "{schema}", public')
        for path in sorted(MIGRATIONS.glob("*.sql")):
            cur.execute(path.read_text(encoding="utf-8"))
    connection.commit()

    yield connection

    connection.rollback()
    with connection.cursor() as cur:
        cur.execute("SET search_path TO public")
        cur.execute(f'DROP SCHEMA "{schema}" CASCADE')
    connection.commit()
    connection.close()


@pytest.fixture(autouse=True)
def clean_tables(conn):
    """Reset the loaded data after every test.

    The schema is built once for the module, but each test asserts on row counts
    and on whether a document is already current, so the tables it writes have to
    start empty. `document_tags` is left alone: it is reference data seeded by the
    migration, not test output.
    """
    yield
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "TRUNCATE documents, document_chunks, ingestion_jobs, data_sources CASCADE"
        )
    conn.commit()


@pytest.fixture
def context(conn, raw_store, qdrant):
    """A load context wired to the real database and a local Qdrant."""
    embedder = build_embedder(DETERMINISTIC_MODEL, dimensions=DIMENSIONS)
    vectors.ensure_collection(qdrant, COLLECTION, DIMENSIONS)

    source_id = postgres_registry.ensure_source(
        conn,
        source_type="google_drive",
        source_name=f"test-source-{uuid.uuid4().hex[:6]}",
        config={"folder_path": "documents/marti"},
    )
    job_id = postgres_registry.start_job(conn, source_id=source_id, trigger_type="test")
    conn.commit()

    return LoadContext(
        store=raw_store,
        vector_client=qdrant,
        collection=COLLECTION,
        embedder=embedder,
        policy=build_policy(default_tag="restricted", rules="actes=internal"),
        source_id=source_id,
        job_id=job_id,
    )


def load(conn, directory: Path, context, **overrides) -> LoadReport:
    """Chunk and load every artifact in `directory`."""
    from dataclasses import replace

    ctx = replace(context, **overrides) if overrides else context
    report = LoadReport()
    for artifact in read_artifacts(directory):
        report.discovered += 1
        chunks = chunk_blocks(
            artifact.blocks,
            max_tokens=64,
            overlap_tokens=0,
            count_tokens=lambda text: max(1, len(text) // 4),
        )
        load_document(conn, artifact, chunks, ctx, report)
    return report


def row(conn, external_id: str = "d-1"):
    return postgres_registry.document_state(
        conn, source_type="google_drive", external_id=external_id
    )


def chunk_texts(conn, document_id) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT chunk_text FROM document_chunks WHERE document_id = %s "
            "ORDER BY chunk_index",
            (document_id,),
        )
        return [text for (text,) in cur.fetchall()]


# ── First load ───────────────────────────────────────────────────────────


def test_first_load_writes_all_three_stores(
    conn, tmp_path, write_artifacts, context, fake_s3, qdrant
) -> None:
    write_artifacts(tmp_path)
    report = load(conn, tmp_path, context)

    assert (report.loaded, report.skipped, report.failed) == (1, 0, 0)
    assert report.uploaded == 1

    state = row(conn)
    assert state is not None
    assert state.chunk_count == 1
    assert state.tag_name == "internal"  # from the actes folder rule
    assert state.vectors_indexed_at is not None
    assert state.embedding_model == DETERMINISTIC_MODEL
    assert state.minio_key.startswith("google_drive/")

    assert fake_s3.objects, "raw bytes were not stored"
    assert "pressupost" in chunk_texts(conn, state.document_id)[0]
    assert (
        vectors.count_document_points(qdrant, COLLECTION, str(state.document_id)) == 1
    )


def test_chunk_rows_carry_locators_for_citation(
    conn, tmp_path, write_artifacts, context
) -> None:
    write_artifacts(tmp_path)
    load(conn, tmp_path, context)
    state = row(conn)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT section_heading, source_locators, qdrant_point_id "
            "FROM document_chunks WHERE document_id = %s",
            (state.document_id,),
        )
        heading, locators, point_id = cur.fetchone()

    assert heading == "Punt 1. Pressupost"
    assert locators == [{"page": 1}]
    assert point_id is not None


def test_qdrant_payload_holds_no_readable_content(
    conn, tmp_path, write_artifacts, context, qdrant
) -> None:
    """Qdrant has no per-caller authorization, so its payload stays opaque."""
    write_artifacts(tmp_path)
    load(conn, tmp_path, context)
    state = row(conn)

    records, _ = qdrant.scroll(collection_name=COLLECTION, limit=10, with_payload=True)
    payload = records[0].payload

    # Exactly the fields a filter or a follow-up lookup needs, and nothing else.
    assert set(payload) == {
        "chunk_id",
        "document_id",
        "chunk_index",
        "tag",
        "source_type",
    }
    assert payload["tag"] == "internal"
    assert payload["document_id"] == str(state.document_id)

    # No text, heading, filename, or folder path anywhere in the payload.
    rendered = str(payload).casefold()
    for secret in ("pressupost", "punt 1", "acta", "marti", ".pdf"):
        assert secret not in rendered


# ── Idempotency ──────────────────────────────────────────────────────────


def test_second_load_of_unchanged_artifacts_changes_nothing(
    conn, tmp_path, write_artifacts, context, fake_s3, qdrant
) -> None:
    write_artifacts(tmp_path)
    load(conn, tmp_path, context)
    first = row(conn)

    second_report = load(conn, tmp_path, context)

    assert (second_report.loaded, second_report.skipped) == (0, 1)
    assert fake_s3.put_calls == 1, "raw bytes were uploaded twice"

    second = row(conn)
    assert second.document_id == first.document_id
    assert second.chunk_count == 1
    assert (
        vectors.count_document_points(qdrant, COLLECTION, str(second.document_id)) == 1
    )

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM documents")
        assert cur.fetchone()[0] == 1


def test_forced_reload_replaces_without_duplicating(
    conn, tmp_path, write_artifacts, context, qdrant
) -> None:
    write_artifacts(tmp_path)
    load(conn, tmp_path, context)
    first = row(conn)

    report = load(conn, tmp_path, context, force=True)

    assert report.loaded == 1
    second = row(conn)
    assert second.document_id == first.document_id
    assert len(chunk_texts(conn, second.document_id)) == 1
    assert (
        vectors.count_document_points(qdrant, COLLECTION, str(second.document_id)) == 1
    )


def test_edited_document_replaces_chunks_and_prunes_stale_vectors(
    conn, tmp_path, write_artifacts, context, qdrant
) -> None:
    """A re-extraction with fewer chunks must not leave the old tail searchable."""
    long_blocks = [
        {
            "order": index,
            "text": f"Punt {index}. " + "text del acord " * 30,
            "char_count": 400,
            "heading": f"Punt {index}",
            "locator": {"page": index},
        }
        for index in range(4)
    ]
    write_artifacts(tmp_path, blocks=long_blocks, raw=b"version one")
    load(conn, tmp_path, context)

    first = row(conn)
    assert first.chunk_count > 1
    document_id = str(first.document_id)

    # Same Drive file, new content: a shorter document and a different hash.
    (tmp_path / "manifest.jsonl").unlink()
    write_artifacts(
        tmp_path,
        blocks=[
            {
                "order": 0,
                "text": "Acta breu.",
                "char_count": 10,
                "heading": None,
                "locator": {"page": 1},
            }
        ],
        raw=b"version two",
    )
    report = load(conn, tmp_path, context)

    assert report.loaded == 1
    second = row(conn)
    assert second.document_id == first.document_id, "identity must be preserved"
    assert second.chunk_count == 1
    assert chunk_texts(conn, second.document_id) == ["Acta breu."]
    assert vectors.count_document_points(qdrant, COLLECTION, document_id) == 1


def test_failed_vector_write_leaves_the_document_stale(
    conn, tmp_path, write_artifacts, context
) -> None:
    """The marker must not be set when Qdrant never accepted the vectors."""

    class BrokenEmbedder:
        model = DETERMINISTIC_MODEL
        dimensions = DIMENSIONS

        def embed(self, texts):
            raise EmbeddingError("embedding backend unavailable")

    write_artifacts(tmp_path)
    with pytest.raises(EmbeddingError):
        load(conn, tmp_path, context, embedder=BrokenEmbedder())

    conn.rollback()
    state = row(conn)
    assert state is not None, "the registry row should exist"
    assert state.vectors_indexed_at is None, "document must not look searchable"

    # A plain re-run repairs it, without --force.
    report = load(conn, tmp_path, context)
    assert report.loaded == 1
    assert row(conn).vectors_indexed_at is not None


def test_model_change_forces_reembedding(
    conn, tmp_path, write_artifacts, context
) -> None:
    """Vectors from two models are not comparable, so a switch cannot be skipped."""
    write_artifacts(tmp_path)
    load(conn, tmp_path, context)

    other = build_embedder(DETERMINISTIC_MODEL, dimensions=DIMENSIONS)
    other.model = "text-embedding-3-small"
    report = load(conn, tmp_path, context, embedder=other)

    assert report.loaded == 1
    assert row(conn).embedding_model == "text-embedding-3-small"


# ── Tags ─────────────────────────────────────────────────────────────────


def test_reload_does_not_silently_reclassify(
    conn, tmp_path, write_artifacts, context
) -> None:
    write_artifacts(tmp_path)
    load(conn, tmp_path, context)
    assert row(conn).tag_name == "internal"

    widening = build_policy(default_tag="public", rules="actes=public")
    report = load(conn, tmp_path, context, policy=widening, force=True)

    assert report.loaded == 1
    assert row(conn).tag_name == "internal", "tag was widened without --reclassify"


def test_reclassify_flag_applies_the_new_tag(
    conn, tmp_path, write_artifacts, context
) -> None:
    write_artifacts(tmp_path)
    load(conn, tmp_path, context)

    load(
        conn,
        tmp_path,
        context,
        policy=build_policy(default_tag="public", rules="actes=public"),
        force=True,
        reclassify=True,
    )
    assert row(conn).tag_name == "public"


def test_unknown_tag_is_refused_with_the_known_ones(conn) -> None:
    with pytest.raises(RegistryError, match="Known tags"):
        postgres_registry.tag_id_for(conn, "confidencial-inventat")


def test_whole_tag_policy_is_validated_before_the_run(conn) -> None:
    """A typo must abort up front, not be discovered document by document."""
    policy = build_policy(
        default_tag="restricted", rules="actes=internal,cartells=publik"
    )
    with pytest.raises(RegistryError, match="'publik'"):
        postgres_registry.assert_tags_exist(conn, policy.candidate_tags)

    # A tag that exists but is only kept, never applied, still has to be real:
    # otherwise `--tag` typos on already-tagged documents pass unnoticed.
    override = build_policy(default_tag="restricted", override="inventat")
    with pytest.raises(RegistryError, match="'inventat'"):
        postgres_registry.assert_tags_exist(conn, override.candidate_tags)

    postgres_registry.assert_tags_exist(
        conn,
        build_policy(default_tag="restricted", rules="actes=internal").candidate_tags,
    )


# ── Job bookkeeping ──────────────────────────────────────────────────────


def test_job_counters_are_recorded(conn, tmp_path, write_artifacts, context) -> None:
    write_artifacts(tmp_path)
    report = load(conn, tmp_path, context)
    postgres_registry.finish_job(
        conn,
        context.job_id,
        status="completed",
        discovered=report.discovered,
        loaded=report.loaded,
        skipped=report.skipped,
        failed=report.failed,
    )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, docs_discovered, docs_ingested, completed_at "
            "FROM ingestion_jobs WHERE job_id = %s",
            (context.job_id,),
        )
        status, discovered, ingested, completed_at = cur.fetchone()

    assert status == "completed"
    assert (discovered, ingested) == (1, 1)
    assert completed_at is not None


def test_section_roles_see_own_tag_and_totgresca_but_not_junta(conn) -> None:
    from ingestion.loading.rbac_seed import ensure_section_rbac

    ensure_section_rbac(conn, {"propaganda", "catering", "junta", "totgresca"})
    conn.commit()

    propaganda = postgres_registry.lookup_user_grants(conn, "role:propaganda")
    catering = postgres_registry.lookup_user_grants(conn, "role:catering")
    junta = postgres_registry.lookup_user_grants(conn, "role:junta")

    assert propaganda is not None
    assert set(propaganda[2]) == {"propaganda", "totgresca"}
    assert not propaganda[3]

    assert catering is not None
    assert set(catering[2]) == {"catering", "totgresca"}
    assert "junta" not in catering[2]

    assert junta is not None
    assert junta[3] is True
    assert "junta" in junta[2]
    assert "restricted" in junta[2]
    assert "propaganda" in junta[2]
    assert "totgresca" in junta[2]


def test_chunk_read_rechecks_the_tag(conn) -> None:
    from ingestion.loading.rbac_seed import ensure_section_rbac

    ensure_section_rbac(conn, {"propaganda"})
    conn.commit()

    with conn.cursor() as cur:
        cur.execute("SELECT tag_id FROM document_tags WHERE tag_name = 'junta'")
        junta_tag = cur.fetchone()
        cur.execute("SELECT tag_id FROM document_tags WHERE tag_name = 'totgresca'")
        tot_tag = cur.fetchone()[0]
        if junta_tag is None:
            cur.execute("INSERT INTO document_tags (tag_name) VALUES ('junta') RETURNING tag_id")
            junta_id = cur.fetchone()[0]
        else:
            junta_id = junta_tag[0]
        cur.execute(
            """
            INSERT INTO documents (
                filename, mime_type, source_uri, tag_id, file_hash_sha256
            ) VALUES
                ('secret.pdf', 'application/pdf', 'drive://j', %s, 'a' || repeat('0', 63)),
                ('totgresca.pdf', 'application/pdf', 'drive://t', %s, 'b' || repeat('0', 63))
            RETURNING document_id
            """,
            (junta_id, tot_tag),
        )
        junta_doc, tot_doc = (row[0] for row in cur.fetchall())
        cur.execute(
            """
            INSERT INTO document_chunks (
                document_id, chunk_index, chunk_text, char_count,
                qdrant_point_id, embedding_model, tag_id
            ) VALUES
                (%s, 0, 'secret junta minutes', 20, gen_random_uuid(), 'test', %s),
                (%s, 0, 'totgresca minutes', 17, gen_random_uuid(), 'test', %s)
            RETURNING chunk_id
            """,
            (junta_doc, junta_id, tot_doc, tot_tag),
        )
        junta_chunk, tot_chunk = (str(row[0]) for row in cur.fetchall())
    conn.commit()

    grants = postgres_registry.lookup_user_grants(conn, "role:propaganda")
    assert grants is not None
    allowed = grants[2]
    secret = postgres_registry.authorized_chunk(conn, junta_chunk, allowed)
    festival = postgres_registry.authorized_chunk(conn, tot_chunk, allowed)
    assert secret is None
    assert festival is not None
    assert festival["tag_name"] == "totgresca"


def test_audit_row_stores_question_and_answer(conn) -> None:
    from ingestion.loading.rbac_seed import ensure_section_rbac

    ensure_section_rbac(conn, {"propaganda"})
    conn.commit()
    grants = postgres_registry.lookup_user_grants(conn, "role:propaganda")
    assert grants is not None
    postgres_registry.insert_audit(
        conn,
        user_id=grants[0],
        action="mcp_tool_call",
        response_status="success",
        query_text="Quantes barres de Damm hi havia?",
        response_text="Segons el full, Disposem 160.",
        chunks_returned=(),
        mcp_tool_name="ask_knowledge_base",
        mcp_client_id="test-host",
        mcp_request_id="req-1",
        granted_scopes=("rag:search",),
        allowed_tags=grants[2],
    )
    conn.commit()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT query_text, response_text, mcp_tool_name FROM audit_logs "
            "ORDER BY log_id DESC LIMIT 1"
        )
        query, answer, tool = cur.fetchone()
    assert query.startswith("Quantes barres")
    assert "160" in answer
    assert tool == "ask_knowledge_base"
