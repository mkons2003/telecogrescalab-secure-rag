"""Persist the ingestion-test artifacts into the hybrid stack.

Reads `data/ingestion_test/` and writes each document to the store that owns its
part of it:

    raw/<id>__<name>      -> MinIO        raw bytes, content-addressed
    manifest.jsonl        -> PostgreSQL   registry row, RBAC tag, chunk text
    extracted/<id>.json   -> Qdrant       one vector per chunk, tag-filterable

    python backend/scripts/load_ingested_data.py
    python backend/scripts/load_ingested_data.py --dry-run
    python backend/scripts/load_ingested_data.py --tag internal --limit 5
    python backend/scripts/load_ingested_data.py --force

Re-running is safe and is the intended way to repair a partial load; the write
ordering that makes that true is described in `ingestion/loading/pipeline.py`.

This script is the command-line front end only: argument handling, connecting to
the three stores, and reporting. The persistence logic lives in
`ingestion.loading` so it can be tested without a CLI.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from dotenv import load_dotenv  # noqa: E402

# Load the repo-root .env explicitly: the script must behave identically
# whether it is launched from the repo root or from backend/.
load_dotenv(REPO_ROOT / ".env")

from config.settings import get_settings  # noqa: E402
from ingestion.chunking import Chunk, chunk_blocks, token_counter  # noqa: E402
from ingestion.embedding import (  # noqa: E402
    DETERMINISTIC_MODEL,
    MODEL_DIMENSIONS,
    EmbeddingError,
    build_embedder,
)
from ingestion.loading import minio_store, postgres_registry  # noqa: E402
from ingestion.loading import qdrant_index as vectors  # noqa: E402
from ingestion.loading.artifacts import (  # noqa: E402
    Artifact,
    ArtifactError,
    read_artifacts,
)
from ingestion.loading.pipeline import (  # noqa: E402
    LoadContext,
    LoadReport,
    load_document,
)
from ingestion.loading.classify import headings_from_blocks  # noqa: E402
from ingestion.loading.postgres_registry import RegistryError  # noqa: E402
from ingestion.loading.rbac_seed import ensure_section_rbac  # noqa: E402
from ingestion.loading.tags import TagPolicy, TagRuleError, build_policy  # noqa: E402

logger = logging.getLogger("load_ingested_data")

SOURCE_NAME = "Google Drive (meeting minutes)"
TRIGGER_TYPE = "manual_load"

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_INPUT = 2
EXIT_CONFIG = 3

Plan = list[tuple[Artifact, tuple[Chunk, ...]]]


def parse_args() -> argparse.Namespace:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--input-dir",
        default=None,
        help="Artifact directory (default: from INGEST_OUTPUT_DIR)",
    )
    parser.add_argument(
        "--tag",
        default=None,
        help=(
            "Assign this RBAC tag to every document in the run, overriding "
            "folder rules. The tag must already exist in document_tags."
        ),
    )
    parser.add_argument(
        "--reclassify",
        action="store_true",
        help=(
            "Allow the resolved tag to replace the tag already stored for a "
            "document. Off by default: changing a tag changes who may read it."
        ),
    )
    parser.add_argument(
        "--replace-missing",
        action="store_true",
        help=(
            "Soft-delete google_drive documents that are not in this run and "
            "remove their Qdrant points. Use when switching corpus folders."
        ),
    )
    parser.add_argument(
        "--embedding-model",
        default=settings.embedding_model,
        help=(
            "Embedding model (default: %(default)s). Pass "
            f"{DETERMINISTIC_MODEL!r} to exercise the pipeline offline with "
            "reproducible, non-semantic vectors."
        ),
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="Stop after N documents (0 = no limit)"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-embed and re-upsert documents even when nothing has changed",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read and chunk the artifacts, then report without writing anything",
    )
    parser.add_argument("--verbose", action="store_true", help="Debug logging")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)-7s %(message)s",
    )

    settings = get_settings()
    input_dir = Path(args.input_dir or settings.ingest_output_dir)
    if not input_dir.is_absolute():
        input_dir = REPO_ROOT / input_dir

    try:
        policy = build_policy(
            default_tag=settings.ingest_default_tag,
            rules=settings.ingest_tag_rules,
            override=args.tag,
            corpus_root=settings.gdrive_folder_path,
        )
    except TagRuleError as exc:
        logger.error("%s", exc)
        return EXIT_CONFIG

    try:
        plan = _build_plan(input_dir, args, settings)
    except ArtifactError as exc:
        logger.error("%s", exc)
        return EXIT_INPUT

    logger.info("Read %d document(s) from %s", len(plan), input_dir)

    if args.dry_run:
        _print_dry_run(plan, policy, input_dir, args.embedding_model)
        return EXIT_OK

    try:
        report, model, collection, bucket = _load(plan, policy, args, settings)
    except (
        EmbeddingError,
        RegistryError,
        minio_store.ObjectStoreError,
        vectors.VectorStoreError,
    ) as exc:
        logger.error("%s", exc)
        return EXIT_CONFIG

    _write_summary(report, input_dir, model, collection, bucket)
    _print_summary(report, model, collection)
    return EXIT_OK if not report.failed else EXIT_PARTIAL


def _build_plan(input_dir: Path, args: argparse.Namespace, settings) -> Plan:
    """Read artifacts and chunk them, before any store is touched.

    Chunking first means a malformed artifact directory or an unreadable raw file
    is reported before a single byte is written anywhere.
    """
    artifacts = list(read_artifacts(input_dir))
    if args.limit:
        artifacts = artifacts[: args.limit]

    counter = token_counter(args.embedding_model)
    return [
        (
            artifact,
            chunk_blocks(
                artifact.blocks,
                max_tokens=settings.chunk_max_tokens,
                overlap_tokens=settings.chunk_overlap_tokens,
                count_tokens=counter,
                document_name=artifact.filename,
            ),
        )
        for artifact in artifacts
    ]


def _load(
    plan: Plan, policy: TagPolicy, args: argparse.Namespace, settings
) -> tuple[LoadReport, str, str, str]:
    embedder = build_embedder(
        args.embedding_model,
        api_key=settings.openai_api_key,
        dimensions=settings.embedding_dimensions
        or MODEL_DIMENSIONS.get(args.embedding_model),
        batch_size=settings.embedding_batch_size,
    )

    store = minio_store.RawObjectStore.from_settings(settings)
    store.ensure_bucket()

    client = vectors.build_client(settings)
    collection = settings.qdrant_collection
    vectors.ensure_collection(client, collection, embedder.dimensions)

    report = LoadReport(discovered=len(plan))

    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        conn.commit()

        discovered_tags = {
            policy.resolve(
                artifact.folder_path,
                filename=artifact.filename,
                headings=headings_from_blocks(artifact.blocks),
            )
            for artifact, _chunks in plan
        }
        ensure_section_rbac(conn, discovered_tags)
        conn.commit()

        if policy.override or policy.rules:
            postgres_registry.assert_tags_exist(conn, policy.candidate_tags)

        source_id = postgres_registry.ensure_source(
            conn,
            source_type="google_drive",
            source_name=SOURCE_NAME,
            config={"folder_path": settings.gdrive_folder_path},
        )
        job_id = postgres_registry.start_job(
            conn, source_id=source_id, trigger_type=TRIGGER_TYPE
        )
        conn.commit()

        ctx = LoadContext(
            store=store,
            vector_client=client,
            collection=collection,
            embedder=embedder,
            policy=policy,
            source_id=source_id,
            job_id=job_id,
            force=args.force,
            reclassify=args.reclassify,
            upsert_batch_size=settings.qdrant_upsert_batch_size,
        )

        for artifact, chunks in plan:
            try:
                load_document(conn, artifact, chunks, ctx, report)
            except (
                ArtifactError,
                EmbeddingError,
                RegistryError,
                minio_store.ObjectStoreError,
                vectors.VectorStoreError,
            ) as exc:
                # One bad document must not abandon the rest of the batch, and
                # its half-written transaction must not leak into the next one.
                conn.rollback()
                report.failed += 1
                logger.error("fail  %s: %s", artifact.filename, exc)
                report.record(
                    status="failed",
                    filename=artifact.filename,
                    external_id=artifact.external_id,
                    error=str(exc),
                )

        if getattr(args, "replace_missing", False):
            kept = [artifact.external_id for artifact, _ in plan]
            removed = postgres_registry.soft_delete_missing(
                conn, source_type="google_drive", keep_external_ids=kept
            )
            for document_id in removed:
                vectors.delete_document_points(client, collection, document_id)
            if removed:
                logger.warning(
                    "Replaced old corpus: soft-deleted %d document(s) not in this run.",
                    len(removed),
                )

        postgres_registry.finish_job(
            conn,
            job_id,
            status="partial" if report.failed else "completed",
            discovered=report.discovered,
            loaded=report.loaded,
            skipped=report.skipped,
            failed=report.failed,
            errors=report.errors,
        )
        conn.commit()

    return report, embedder.model, collection, store.bucket


def _print_dry_run(plan: Plan, policy: TagPolicy, input_dir: Path, model: str) -> None:
    print()
    print(f"Dry run over {input_dir} (nothing written)")
    print(f"Embedding model   {model}")
    print()
    for artifact, chunks in plan:
        print(
            f"  {artifact.filename}  ->  {len(chunks)} chunk(s), "
            f"tag={policy.resolve(artifact.folder_path, filename=artifact.filename, headings=headings_from_blocks(artifact.blocks))}, "
            f"raw={'yes' if artifact.raw_path else 'MISSING'}"
        )
    print()
    print(f"Documents         {len(plan)}")
    print(f"Chunks            {sum(len(chunks) for _, chunks in plan)}")


def _write_summary(
    report: LoadReport, input_dir: Path, model: str, collection: str, bucket: str
) -> None:
    (input_dir / "load_summary.json").write_text(
        json.dumps(
            {
                "embedding_model": model,
                "qdrant_collection": collection,
                "minio_bucket": bucket,
                "discovered": report.discovered,
                "loaded": report.loaded,
                "skipped": report.skipped,
                "failed": report.failed,
                "chunks": report.chunks,
                "objects_uploaded": report.uploaded,
                "documents": report.rows,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _print_summary(report: LoadReport, model: str, collection: str) -> None:
    print()
    print(f"Documents read    {report.discovered}")
    print(f"Loaded            {report.loaded}")
    print(f"Skipped           {report.skipped}")
    print(f"Failed            {report.failed}")
    print(f"Chunks indexed    {report.chunks}")
    print(f"Objects uploaded  {report.uploaded}")
    print(f"Embedding model   {model}")
    print(f"Qdrant collection {collection}")

    if report.failed:
        print()
        print("Failures:")
        for row in report.errors:
            print(f"  - {row['filename']}: {row['error']}")


if __name__ == "__main__":
    raise SystemExit(main())
