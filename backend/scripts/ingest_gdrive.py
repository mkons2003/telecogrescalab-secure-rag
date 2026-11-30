"""Load selected Drive section folders into MinIO, Postgres and Qdrant.

Runs on a machine that can reach those stores (Estornell). The laptop is only
needed once, to consent with the Google account that can read the folders.

    python backend/scripts/ingest_gdrive.py --list-only
    python backend/scripts/ingest_gdrive.py --min-year 2024 --dry-run
    python backend/scripts/ingest_gdrive.py --min-year 2024
    python backend/scripts/ingest_gdrive.py --sections "JUNTA,CATERING" --limit 20

Default sections are the blue folders of the first kapo load. Only year
folders at or after `--min-year` (default 2024) are entered under each
section root.
"""

from __future__ import annotations

import argparse
import logging
import sys
import tempfile
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

from config.settings import get_settings  # noqa: E402
from ingestion.chunking import chunk_blocks, token_counter  # noqa: E402
from ingestion.embedding import (  # noqa: E402
    MODEL_DIMENSIONS,
    EmbeddingError,
    build_embedder,
)
from ingestion.extraction import extract as extract_text  # noqa: E402
from ingestion.extraction.models import UnsupportedMediaTypeError  # noqa: E402
from ingestion.extraction.registry import (  # noqa: E402
    EXTENSION_FALLBACKS,
    SUPPORTED_MEDIA_TYPES,
)
from ingestion.gdrive import (  # noqa: E402
    FolderNotFoundError,
    GDriveClient,
    authenticated_user,
    build_drive_service,
)
from ingestion.gdrive.auth import CredentialsError  # noqa: E402
from ingestion.gdrive.filters import BLUE_SECTION_FOLDERS  # noqa: E402
from ingestion.gdrive.models import DriveFile, DriveFolder  # noqa: E402
from ingestion.loading import minio_store, postgres_registry  # noqa: E402
from ingestion.loading import qdrant_index as vectors  # noqa: E402
from ingestion.loading.artifacts import Artifact  # noqa: E402
from ingestion.loading.classify import headings_from_blocks  # noqa: E402
from ingestion.loading.pipeline import (  # noqa: E402
    LoadContext,
    LoadReport,
    load_document,
    parse_timestamp,
)
from ingestion.loading.postgres_registry import RegistryError  # noqa: E402
from ingestion.loading.rbac_seed import ensure_section_rbac  # noqa: E402
from ingestion.loading.tags import TagPolicy, TagRuleError, build_policy  # noqa: E402
from ingestion.records import build_record  # noqa: E402

logger = logging.getLogger("ingest_gdrive")

SOURCE_NAME = "Google Drive (section folders)"
TRIGGER_TYPE = "gdrive_section_ingest"

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_CONFIG = 2
EXIT_AUTH = 3

# Pathological PDFs have hung the loader for 15+ minutes at 100% CPU.
# SIGALRM cannot interrupt pdfplumber's native code, so extract runs in a
# child process that we kill on timeout. Budget scales with size; PAU and
# other large text-heavy project docs get up to 30 minutes (they often hold
# a whole edition's worth of info and previously timed out at 10 min).
MAX_DOWNLOAD_BYTES = 40 * 1024 * 1024
EXTRACT_TIMEOUT_SECONDS = 180
EXTRACT_TIMEOUT_MAX_SECONDS = 1800

# CAD / planols / evacuation drawings rarely yield useful text — skip before
# download so a retry pass does not burn ~45s per drawing again.
_DRAWING_NAME_TOKENS = (
    "planol",
    "plànol",
    "plano_",
    "planols_",
    "cad0",
    "implantacio",
    "implantació",
    "contraincend",
    "dispositiu",
    "evacuacio",
    "evacuació",
    "vies i sortides",
    "vies_i_sortides",
    "ubicacio",
    "ubicació",
    "extintor",
    "hidrant",
    "contraincendi",
    "pista.pdf",
    "tanques",
    "posicions seguretat",
    "ocupacio",
    "ocupació",
    "arees_public",
    "àrees_public",
)

_CRITICAL_TEXT_TOKENS = (
    "pau",
    "factura",
    "sencer",
    "memoria",
    "memòria",
    "resolucio",
    "resolució",
    "bases",
    "edicte",
    "contracte",
    "projecte",
    "clt500",
    "pressupost",
    "bopb",
    "text-refos",
    "text refos",
    "declaracio_responsable",
    "declaracio responsable",
    "declaració responsable",
    "document_basic",
    "document basic",
    "document-basic",
    "icub",
    "justificacio",
    "justificació",
    "telecogresca_25",
    "wiki de la bonavice",
    "calculadora",
    "tasques vice",
    "instancia_justificacio",
    "instància",
)


class ExtractTimeoutError(TimeoutError):
    """Raised when text extraction exceeds its size-based budget."""


def parse_args() -> argparse.Namespace:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--sections",
        default=",".join(BLUE_SECTION_FOLDERS),
        help=(
            "Comma-separated Drive folder names at My Drive root "
            "(default: blue sections of the first load)"
        ),
    )
    parser.add_argument(
        "--min-year",
        type=int,
        default=2024,
        help="Only enter year folders at or after this year (default: %(default)s)",
    )
    parser.add_argument(
        "--max-year",
        type=int,
        default=None,
        help="Only enter year folders at or before this year (default: no upper bound)",
    )
    parser.add_argument(
        "--corpus-root",
        default="",
        help=(
            "Path prefix stripped before the section name when tagging. "
            "Empty when section folders sit at My Drive root (default)."
        ),
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="Stop after N files (0 = no limit)"
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="Discover files without downloading or writing stores",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Download and extract, then report tags/chunks without writing stores",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-embed even when the document is unchanged",
    )
    parser.add_argument(
        "--reclassify",
        action="store_true",
        help="Allow the resolved tag to replace an existing classification",
    )
    parser.add_argument(
        "--embedding-model",
        default=settings.embedding_model,
        help="Embedding model (default: %(default)s)",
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
    sections = [part.strip() for part in args.sections.split(",") if part.strip()]
    if not sections:
        logger.error("No sections given.")
        return EXIT_CONFIG

    try:
        policy = build_policy(
            default_tag=settings.ingest_default_tag,
            rules=settings.ingest_tag_rules,
            corpus_root=args.corpus_root,
        )
    except TagRuleError as exc:
        logger.error("%s", exc)
        return EXIT_CONFIG

    try:
        service, identity = _connect(settings)
    except CredentialsError as exc:
        logger.error("%s", exc)
        return EXIT_AUTH

    logger.info("Authenticated as %s <%s>", identity["name"], identity["email"])
    email = identity["email"].casefold()
    expected = (settings.gdrive_account_email or "").casefold()
    if expected and email != expected:
        logger.error(
            "Wrong Google account %s (expected %s). Delete "
            "secrets/gdrive-token.json and consent again with the Drive account.",
            identity["email"],
            settings.gdrive_account_email,
        )
        return EXIT_AUTH
    if not expected and not email.endswith("@telecogresca.com"):
        logger.error(
            "Wrong Google account %s. Section folders are on @telecogresca.com. "
            "Delete secrets/gdrive-token.json and consent again with that account.",
            identity["email"],
        )
        return EXIT_AUTH

    # Each Telecogresca section is its own Shared Drive, not a My Drive folder.
    probe = GDriveClient(service)
    drives_by_name = {d.name.casefold(): d for d in probe.list_shared_drives()}
    logger.info("Visible shared drives: %d", len(drives_by_name))

    discovered: list = []
    skipped_rows: list[dict] = []
    missing_sections: list[str] = []
    # Keep one client per drive so downloads still pass supportsAllDrives.
    clients: dict[str, GDriveClient] = {}

    for section in sections:
        drive = drives_by_name.get(section.casefold())
        if drive is None:
            logger.error("No shared drive named %r", section)
            missing_sections.append(section)
            continue
        client = GDriveClient(service, shared_drive_id=drive.id)
        clients[section] = client
        root = DriveFolder(id=drive.id, name=drive.name, path=drive.name)
        logger.info("Section %s -> shared drive %s", section, drive.id)
        for drive_file, skip in client.walk(
            root, min_year=args.min_year, max_year=args.max_year
        ):
            if skip is not None:
                skipped_rows.append(
                    {
                        "section": section,
                        "name": skip.file.name,
                        "path": skip.file.folder_path,
                        "reason": skip.reason,
                    }
                )
                continue
            assert drive_file is not None
            if not _is_extractable(drive_file):
                skipped_rows.append(
                    {
                        "section": section,
                        "name": drive_file.name,
                        "path": drive_file.folder_path,
                        "reason": f"unsupported media {drive_file.mime_type}",
                    }
                )
                continue
            if _is_low_value_drawing(drive_file.name):
                skipped_rows.append(
                    {
                        "section": section,
                        "name": drive_file.name,
                        "path": drive_file.folder_path,
                        "reason": "planol/CAD drawing (no useful text)",
                    }
                )
                continue
            size = drive_file.size_bytes
            if size is not None and size > MAX_DOWNLOAD_BYTES:
                skipped_rows.append(
                    {
                        "section": section,
                        "name": drive_file.name,
                        "path": drive_file.folder_path,
                        "reason": f"file too large ({size} bytes)",
                    }
                )
                continue
            discovered.append((section, drive_file))
            if args.limit and len(discovered) >= args.limit:
                break
        if args.limit and len(discovered) >= args.limit:
            break

    logger.info(
        "Discovered %d file(s) under %d section(s); skipped %d item(s).",
        len(discovered),
        len(sections) - len(missing_sections),
        len(skipped_rows),
    )
    if missing_sections:
        logger.warning("Missing section folders: %s", ", ".join(missing_sections))

    if args.list_only:
        for section, drive_file in discovered:
            tag = policy.resolve(drive_file.folder_path, filename=drive_file.name)
            print(
                f"found  [{section}] {drive_file.folder_path}/{drive_file.name} "
                f"-> tag={tag}"
            )
        print()
        print(f"Files             {len(discovered)}")
        print(f"Skipped           {len(skipped_rows)}")
        print(f"Missing sections  {len(missing_sections)}")
        return EXIT_OK if not missing_sections else EXIT_PARTIAL

    default_client = next(iter(clients.values()), probe)

    if args.dry_run:
        return _dry_run(clients, default_client, discovered, policy, args, settings)

    try:
        report = _load(clients, default_client, discovered, policy, args, settings)
    except (
        EmbeddingError,
        RegistryError,
        minio_store.ObjectStoreError,
        vectors.VectorStoreError,
        CredentialsError,
    ) as exc:
        logger.error("%s", exc)
        return EXIT_CONFIG

    _print_summary(report)
    if missing_sections or report.failed:
        return EXIT_PARTIAL
    return EXIT_OK


def _connect(settings):
    client_secrets = (
        Path(settings.google_oauth_client_secrets)
        if settings.google_oauth_client_secrets
        else None
    )
    if client_secrets and not client_secrets.is_absolute():
        client_secrets = REPO_ROOT / client_secrets
    token_path = Path(settings.google_oauth_token_path)
    if not token_path.is_absolute():
        token_path = REPO_ROOT / token_path
    service_account = (
        Path(settings.google_application_credentials)
        if settings.google_application_credentials
        else None
    )
    if service_account and not service_account.is_absolute():
        service_account = REPO_ROOT / service_account
    try:
        if service_account is not None and not service_account.exists():
            service_account = None
    except OSError:
        service_account = None

    try:
        client_ok = bool(client_secrets and client_secrets.exists())
    except OSError:
        client_ok = False

    service = build_drive_service(
        client_secrets_path=client_secrets if client_ok else None,
        token_path=token_path,
        service_account_path=service_account,
        token_json=settings.google_oauth_token_json or None,
        service_account_json=settings.google_service_account_json or None,
    )
    identity = authenticated_user(service)
    return service, identity


def _client_for(
    clients: dict[str, GDriveClient], default: GDriveClient, section: str
) -> GDriveClient:
    return clients.get(section, default)


def _dry_run(
    clients: dict[str, GDriveClient],
    default_client: GDriveClient,
    discovered,
    policy: TagPolicy,
    args,
    settings,
) -> int:
    counter = token_counter(args.embedding_model)
    print()
    print("Dry run (download + extract, nothing written to stores)")
    print()
    ok = 0
    failed = 0
    for section, drive_file in discovered:
        try:
            artifact, chunks = _prepare(
                _client_for(clients, default_client, section),
                drive_file,
                settings,
                counter,
            )
        except Exception as exc:  # noqa: BLE001 — report and continue
            failed += 1
            print(f"fail  [{section}] {drive_file.name}: {exc}")
            continue
        tag = policy.resolve(
            artifact.folder_path,
            filename=artifact.filename,
            headings=headings_from_blocks(artifact.blocks),
        )
        ok += 1
        print(
            f"ok    [{section}] {artifact.folder_path}/{artifact.filename} "
            f"-> tag={tag}, chunks={len(chunks)}"
        )
        if artifact.raw_path and artifact.raw_path.exists():
            artifact.raw_path.unlink(missing_ok=True)
    print()
    print(f"Prepared          {ok}")
    print(f"Failed            {failed}")
    return EXIT_OK if not failed else EXIT_PARTIAL


def _load(
    clients: dict[str, GDriveClient],
    default_client: GDriveClient,
    discovered,
    policy: TagPolicy,
    args,
    settings,
) -> LoadReport:
    embedder = build_embedder(
        args.embedding_model,
        api_key=settings.openai_api_key,
        dimensions=settings.embedding_dimensions
        or MODEL_DIMENSIONS.get(args.embedding_model),
        batch_size=settings.embedding_batch_size,
    )
    store = minio_store.RawObjectStore.from_settings(settings)
    store.ensure_bucket()
    vector_client = vectors.build_client(settings)
    collection = settings.qdrant_collection
    vectors.ensure_collection(vector_client, collection, embedder.dimensions)
    counter = token_counter(args.embedding_model)

    report = LoadReport(discovered=len(discovered))
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        conn.commit()

        source_id = postgres_registry.ensure_source(
            conn,
            source_type="google_drive",
            source_name=SOURCE_NAME,
            config={
                "sections": [section for section, _ in discovered],
                "min_year": args.min_year,
            },
        )
        job_id = postgres_registry.start_job(
            conn, source_id=source_id, trigger_type=TRIGGER_TYPE
        )
        conn.commit()

        ctx = LoadContext(
            store=store,
            vector_client=vector_client,
            collection=collection,
            embedder=embedder,
            policy=policy,
            source_id=source_id,
            job_id=job_id,
            force=args.force,
            reclassify=args.reclassify,
            upsert_batch_size=settings.qdrant_upsert_batch_size,
        )

        prepared_tags: set[str] = set()
        for section, drive_file in discovered:
            raw_path: Path | None = None
            try:
                logger.info("load  [%s] %s", section, drive_file.name)
                if not args.force and _skip_unchanged_remote(
                    conn, drive_file, embedding_model=args.embedding_model, report=report
                ):
                    conn.commit()
                    continue
                # Release any read transaction before download/extract so a
                # pathological PDF cannot leave Postgres idle-in-transaction.
                conn.commit()
                artifact, chunks = _prepare(
                    _client_for(clients, default_client, section),
                    drive_file,
                    settings,
                    counter,
                )
                raw_path = artifact.raw_path
                tag = policy.resolve(
                    artifact.folder_path,
                    filename=artifact.filename,
                    headings=headings_from_blocks(artifact.blocks),
                )
                prepared_tags.add(tag)
                ensure_section_rbac(conn, prepared_tags)
                conn.commit()
                load_document(conn, artifact, chunks, ctx, report)
            except Exception as exc:  # noqa: BLE001 — one bad file must not abort the run
                conn.rollback()
                report.failed += 1
                logger.error("fail  [%s] %s: %s", section, drive_file.name, exc)
                report.record(
                    status="failed",
                    filename=drive_file.name,
                    external_id=drive_file.id,
                    error=str(exc),
                )
            finally:
                if raw_path is not None:
                    raw_path.unlink(missing_ok=True)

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
    return report


def _is_extractable(drive_file: DriveFile) -> bool:
    """True when we have a text extractor for this Drive file's bytes.

    Images, video, audio, pptx, zip, … are skipped before download: they
    cannot enter the RAG corpus and only burn Drive quota and wall time
    (especially under MULTIMEDIA).
    """
    mime = drive_file.export_mime_type or drive_file.mime_type
    if mime in SUPPORTED_MEDIA_TYPES:
        return True
    name = drive_file.name.casefold()
    return any(name.endswith(ext) for ext in EXTENSION_FALLBACKS)


def _is_low_value_drawing(filename: str) -> bool:
    """True for CAD/planol/evacuation drawings that almost never yield RAG text."""
    name = filename.casefold()
    return any(token in name for token in _DRAWING_NAME_TOKENS)


def _skip_unchanged_remote(conn, drive_file: DriveFile, *, embedding_model: str, report: LoadReport) -> bool:
    """Skip download when registry already has this Drive revision indexed.

    Comparing `external_modified_at` avoids re-extracting pathological PDFs
    that already live in Postgres/Qdrant (the SHA check needs the bytes).
    Also skips Drive *copies* of the same filename that are already indexed
    under another external_id (common for PAU / signed duplicates).
    """
    state = postgres_registry.document_state(
        conn, source_type="google_drive", external_id=drive_file.id
    )
    if (
        state is not None
        and state.vectors_indexed_at is not None
        and state.chunk_count > 0
        and state.minio_key is not None
        and state.embedding_model == embedding_model
    ):
        remote_mtime = parse_timestamp(drive_file.modified_time)
        if (
            remote_mtime is not None
            and state.external_modified_at is not None
            and state.external_modified_at == remote_mtime
        ):
            report.skipped += 1
            logger.info(
                "skip  %s (unchanged mtime, %d chunks)",
                drive_file.name,
                state.chunk_count,
            )
            report.record(
                status="skipped",
                filename=drive_file.name,
                external_id=drive_file.id,
                document_id=str(state.document_id),
                reason="unchanged Drive modifiedTime",
            )
            return True

    dup = postgres_registry.indexed_document_by_filename(
        conn,
        source_type="google_drive",
        filename=drive_file.name,
        embedding_model=embedding_model,
    )
    if dup is not None and dup.chunk_count > 0:
        report.skipped += 1
        logger.info(
            "skip  %s (duplicate filename already indexed, %d chunks)",
            drive_file.name,
            dup.chunk_count,
        )
        report.record(
            status="skipped",
            filename=drive_file.name,
            external_id=drive_file.id,
            document_id=str(dup.document_id),
            reason="duplicate filename already indexed",
        )
        return True
    return False


def _extract_budget_seconds(downloaded) -> int:
    """More wall time for large / PAU docs; still capped so a hang cannot stall forever."""
    name = downloaded.suggested_filename.casefold()
    size = len(downloaded.content)
    # Edition-critical / dense text packs — give the full budget.
    if any(token in name for token in _CRITICAL_TEXT_TOKENS):
        return EXTRACT_TIMEOUT_MAX_SECONDS
    # Safety net if a drawing slipped past discovery skip.
    if _is_low_value_drawing(name):
        return 45
    # 3 min base + 1 min per 5 MiB, capped at the max budget.
    extra = (size // (5 * 1024 * 1024)) * 60
    return min(EXTRACT_TIMEOUT_MAX_SECONDS, max(EXTRACT_TIMEOUT_SECONDS, EXTRACT_TIMEOUT_SECONDS + extra))


def _extract_with_timeout(downloaded):
    """Run extract in a child process so pathological PDFs can be killed."""
    import multiprocessing as mp

    budget = _extract_budget_seconds(downloaded)
    queue: mp.Queue = mp.Queue(1)
    process = mp.Process(
        target=_extract_worker,
        args=(downloaded, queue),
        daemon=True,
    )
    process.start()
    process.join(budget)
    if process.is_alive():
        process.terminate()
        process.join(5)
        if process.is_alive():
            process.kill()
            process.join(5)
        raise ExtractTimeoutError(
            f"extract exceeded {budget}s ({downloaded.suggested_filename})"
        )
    if process.exitcode not in (0, None):
        raise RuntimeError(
            f"extract worker exited {process.exitcode} "
            f"({downloaded.suggested_filename})"
        )
    if queue.empty():
        raise RuntimeError(
            f"extract worker returned no result ({downloaded.suggested_filename})"
        )
    status, payload = queue.get()
    if status == "ok":
        return payload
    raise payload


def _extract_worker(downloaded, queue) -> None:
    try:
        queue.put(("ok", extract_text(downloaded)))
    except BaseException as exc:  # noqa: BLE001 - re-raise in parent
        queue.put(("err", exc))


def _prepare(client, drive_file, settings, counter):
    downloaded = client.download(drive_file)
    if len(downloaded.content) > MAX_DOWNLOAD_BYTES:
        raise UnsupportedMediaTypeError(
            f"downloaded payload too large ({len(downloaded.content)} bytes) "
            f"({drive_file.name})"
        )
    extracted = _extract_with_timeout(downloaded)
    record = build_record(downloaded, extracted)
    suffix = "__" + Path(downloaded.suggested_filename).name
    handle = tempfile.NamedTemporaryFile(
        prefix="gdrive_", suffix=suffix, delete=False
    )
    try:
        handle.write(downloaded.content)
    finally:
        handle.close()
    raw_path = Path(handle.name)
    artifact = Artifact(
        source=record.source,
        extraction=record.extraction,
        blocks=record.blocks,
        raw_path=raw_path,
    )
    chunks = chunk_blocks(
        artifact.blocks,
        max_tokens=settings.chunk_max_tokens,
        overlap_tokens=settings.chunk_overlap_tokens,
        count_tokens=counter,
        document_name=artifact.filename,
    )
    return artifact, chunks


def _print_summary(report: LoadReport) -> None:
    print()
    print(f"Documents read    {report.discovered}")
    print(f"Loaded            {report.loaded}")
    print(f"Skipped           {report.skipped}")
    print(f"Failed            {report.failed}")
    print(f"Chunks indexed    {report.chunks}")
    print(f"Objects uploaded  {report.uploaded}")
    if report.failed:
        print()
        print("Failures:")
        for row in report.errors:
            print(f"  - {row['filename']}: {row['error']}")


if __name__ == "__main__":
    raise SystemExit(main())
