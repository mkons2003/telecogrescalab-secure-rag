"""First end-to-end Google Drive ingestion test.

Reads a Drive folder subtree, extracts text with full source traceability, and
writes the result to local files. Nothing is written to PostgreSQL, Qdrant, or
MinIO: this run exists to prove that authentication, discovery, download, and
extraction all work against real documents before any data is persisted.

    python backend/scripts/test_gdrive_ingestion.py
    python backend/scripts/test_gdrive_ingestion.py --list-only
    python backend/scripts/test_gdrive_ingestion.py --folder-path "documents/marti" --limit 5

Output lands in `data/ingestion_test/` (gitignored):

    manifest.jsonl          one traceability record per document
    extracted/<id>.json     the same record, one file per document
    raw/<id>__<name>        the exact bytes downloaded from Drive
    summary.json            counts, warnings, and per-file outcomes
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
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
from ingestion.extraction import extract as extract_text  # noqa: E402
from ingestion.extraction.models import UnsupportedMediaTypeError  # noqa: E402
from ingestion.gdrive import (  # noqa: E402
    FolderNotFoundError,
    GDriveClient,
    authenticated_user,
    build_drive_service,
)
from ingestion.gdrive.auth import CredentialsError  # noqa: E402
from ingestion.records import build_record  # noqa: E402

logger = logging.getLogger("gdrive_ingestion_test")


@dataclass
class RunReport:
    """Counters and per-file outcomes for one test run."""

    discovered: int = 0
    ingested: int = 0
    skipped: int = 0
    failed: int = 0
    total_chars: int = 0
    rows: list[dict[str, object]] = field(default_factory=list)

    def record(self, **row: object) -> None:
        self.rows.append(row)


def parse_args() -> argparse.Namespace:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--folder-path",
        default=settings.gdrive_folder_path,
        help="Slash-separated path inside My Drive (default: %(default)s)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Where to write artifacts (default: from INGEST_OUTPUT_DIR)",
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="Stop after N files (0 = no limit)"
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="Discover and report files without downloading them",
    )
    parser.add_argument(
        "--no-raw",
        action="store_true",
        help="Do not keep the downloaded bytes on disk",
    )
    parser.add_argument("--verbose", action="store_true", help="Debug logging")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)-7s %(message)s",
    )
    # The Google client library logs a benign file_cache warning at import time.
    logging.getLogger("googleapiclient.discovery_cache").setLevel(logging.ERROR)

    settings = get_settings()
    output_dir = Path(args.output_dir or settings.ingest_output_dir)
    if not output_dir.is_absolute():
        output_dir = REPO_ROOT / output_dir

    try:
        service = build_drive_service(
            client_secrets_path=_resolve(settings.google_oauth_client_secrets),
            token_path=_resolve(settings.google_oauth_token_path),
            service_account_path=_resolve(settings.google_application_credentials),
            token_json=settings.google_oauth_token_json or None,
            service_account_json=settings.google_service_account_json or None,
        )
    except CredentialsError as exc:
        logger.error("%s", exc)
        return 2

    identity = authenticated_user(service)
    logger.info("Authenticated as %s (%s)", identity["email"], identity["name"])
    if settings.gdrive_account_email and identity["email"].casefold() != (
        settings.gdrive_account_email.casefold()
    ):
        logger.warning(
            "Expected %s but consented as %s. Delete %s and re-run to switch "
            "accounts.",
            settings.gdrive_account_email,
            identity["email"],
            settings.google_oauth_token_path,
        )

    client = GDriveClient(
        service, shared_drive_id=settings.gdrive_shared_drive_id or None
    )

    try:
        folder = client.resolve_folder_path(args.folder_path)
    except FolderNotFoundError as exc:
        logger.error("%s", exc)
        return 3
    logger.info("Resolved %r -> folder id %s", folder.path, folder.id)

    report = _run(client, folder, args, output_dir)
    _print_summary(report, folder.path, output_dir, args.list_only)
    return 0 if report.failed == 0 else 1


def _run(client, folder, args, output_dir: Path) -> RunReport:
    report = RunReport()
    manifest_path = output_dir / "manifest.jsonl"

    if not args.list_only:
        (output_dir / "extracted").mkdir(parents=True, exist_ok=True)
        if not args.no_raw:
            (output_dir / "raw").mkdir(parents=True, exist_ok=True)
        manifest_path.write_text("", encoding="utf-8")

    for drive_file, skipped in client.walk(folder):
        if skipped is not None:
            report.discovered += 1
            report.skipped += 1
            logger.info("skip  %s (%s)", skipped.file.name, skipped.reason)
            report.record(
                status="skipped",
                filename=skipped.file.name,
                folder=skipped.file.folder_path,
                reason=skipped.reason,
            )
            continue

        assert drive_file is not None
        report.discovered += 1

        if args.limit and report.discovered > args.limit:
            logger.info("Reached --limit %d; stopping discovery.", args.limit)
            report.discovered -= 1
            break

        if args.list_only:
            logger.info(
                "found %s  [%s]  %s",
                drive_file.name,
                drive_file.mime_type,
                drive_file.folder_path,
            )
            report.record(
                status="listed",
                filename=drive_file.name,
                folder=drive_file.folder_path,
                mime_type=drive_file.mime_type,
                size_bytes=drive_file.size_bytes,
                source_uri=drive_file.source_uri,
            )
            continue

        try:
            downloaded = client.download(drive_file)
            extracted = extract_text(downloaded)
        except UnsupportedMediaTypeError as exc:
            report.skipped += 1
            logger.info("skip  %s (%s)", drive_file.name, exc)
            report.record(
                status="skipped",
                filename=drive_file.name,
                folder=drive_file.folder_path,
                reason=str(exc),
            )
            continue
        except Exception as exc:  # noqa: BLE001 - report and continue the batch
            report.failed += 1
            logger.error("fail  %s: %s", drive_file.name, exc)
            report.record(
                status="failed",
                filename=drive_file.name,
                folder=drive_file.folder_path,
                error=str(exc),
            )
            continue

        record = build_record(downloaded, extracted)
        _write_artifacts(record, downloaded, output_dir, manifest_path, args.no_raw)

        report.ingested += 1
        report.total_chars += extracted.char_count
        logger.info(
            "ok    %s  %d blocks, %d chars%s",
            drive_file.name,
            len(extracted.blocks),
            extracted.char_count,
            f", {len(extracted.warnings)} warning(s)" if extracted.warnings else "",
        )
        report.record(
            status="ingested",
            filename=drive_file.name,
            folder=drive_file.folder_path,
            mime_type=downloaded.effective_mime_type,
            blocks=len(extracted.blocks),
            chars=extracted.char_count,
            sha256=downloaded.sha256[:12],
            source_uri=drive_file.source_uri,
            warnings=list(extracted.warnings),
        )

    if not args.list_only:
        (output_dir / "summary.json").write_text(
            json.dumps(
                {
                    "folder_path": folder.path,
                    "folder_id": folder.id,
                    "discovered": report.discovered,
                    "ingested": report.ingested,
                    "skipped": report.skipped,
                    "failed": report.failed,
                    "total_chars": report.total_chars,
                    "files": report.rows,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    return report


def _write_artifacts(record, downloaded, output_dir, manifest_path, no_raw) -> None:
    payload = record.as_dict()

    with manifest_path.open("a", encoding="utf-8") as manifest:
        manifest.write(json.dumps(payload, ensure_ascii=False) + "\n")

    document_id = downloaded.file.id
    (output_dir / "extracted" / f"{document_id}.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    if not no_raw:
        safe_name = _safe_filename(downloaded.suggested_filename)
        (output_dir / "raw" / f"{document_id}__{safe_name}").write_bytes(
            downloaded.content
        )


def _safe_filename(name: str) -> str:
    keep = " ._-()[]"
    cleaned = "".join(ch if ch.isalnum() or ch in keep else "_" for ch in name)
    return cleaned.strip() or "unnamed"


def _resolve(path_value: str | None) -> Path | None:
    """Interpret a configured path relative to the repository root."""
    if not path_value:
        return None
    path = Path(path_value)
    return path if path.is_absolute() else REPO_ROOT / path


def _print_summary(
    report: RunReport, folder_path: str, output_dir: Path, list_only: bool
) -> None:
    print()
    print(f"Folder            {folder_path}")
    print(f"Files discovered  {report.discovered}")
    if list_only:
        print("Mode              list-only (nothing downloaded)")
        return
    print(f"Ingested          {report.ingested}")
    print(f"Skipped           {report.skipped}")
    print(f"Failed            {report.failed}")
    print(f"Characters        {report.total_chars:,}")
    print(f"Artifacts         {output_dir}")

    warned = [row for row in report.rows if row.get("warnings")]
    if warned:
        print()
        print("Documents with extraction warnings (likely scanned or empty):")
        for row in warned:
            print(f"  - {row['filename']}: {'; '.join(row['warnings'])}")


if __name__ == "__main__":
    raise SystemExit(main())
