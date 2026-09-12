"""Google Drive discovery and download.

Three operations, in the order an ingestion run needs them:

1. `resolve_folder_path("documents/marti")` — turn the path a human knows into
   the folder ID the API needs, one segment at a time.
2. `walk(folder)` — yield every file underneath it, recursively, carrying the
   folder chain so traceability survives.
3. `download(file)` — fetch bytes, exporting Google-native files to a format a
   parser can read.
"""

from __future__ import annotations

import hashlib
import io
import logging
from collections.abc import Iterator
from dataclasses import dataclass

from googleapiclient.discovery import Resource
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from ingestion.gdrive.models import (
    FOLDER_MIME,
    SHORTCUT_MIME,
    DriveFile,
    DriveFolder,
    DownloadedFile,
)

logger = logging.getLogger(__name__)

FILE_FIELDS = (
    "id,name,mimeType,size,md5Checksum,createdTime,modifiedTime,"
    "webViewLink,parents,trashed"
)
LIST_FIELDS = f"nextPageToken,files({FILE_FIELDS})"

# Drive's own limit on exporting a Google-native document.
EXPORT_SIZE_LIMIT_BYTES = 10 * 1024 * 1024


class FolderNotFoundError(RuntimeError):
    """A path segment did not resolve to exactly one folder."""


def _is_transient(exception: BaseException) -> bool:
    """Retry rate limits and server errors; fail fast on 401/403/404."""
    if isinstance(exception, HttpError):
        return exception.resp.status in {429, 500, 502, 503, 504}
    return isinstance(exception, (TimeoutError, ConnectionError))


_with_retry = retry(
    retry=retry_if_exception(_is_transient),
    wait=wait_exponential(multiplier=1, min=1, max=30),
    stop=stop_after_attempt(5),
    reraise=True,
)


@dataclass(frozen=True, slots=True)
class SkippedFile:
    """A discovered item that ingestion deliberately did not process."""

    file: DriveFile
    reason: str


class GDriveClient:
    """Read-only Drive client scoped to one folder subtree."""

    def __init__(self, service: Resource, *, shared_drive_id: str | None = None) -> None:
        self._service = service
        self._shared_drive_id = shared_drive_id or None

    # ── Discovery ────────────────────────────────────────────────────────

    def resolve_folder_path(self, path: str) -> DriveFolder:
        """Resolve a slash-separated folder path to its Drive folder.

        The path is relative to "My Drive" (or to the shared drive root when
        `shared_drive_id` is set). Leading names such as "La meva unitat" or
        "My Drive" are the root itself and are skipped if present.
        """
        segments = [part.strip() for part in path.split("/") if part.strip()]
        root_aliases = {"my drive", "la meva unitat", "mi unidad", "root"}
        while segments and segments[0].casefold() in root_aliases:
            segments.pop(0)

        parent_id = self._shared_drive_id or "root"
        walked: list[str] = []

        for segment in segments:
            matches = self._find_folders(segment, parent_id)
            if not matches:
                location = "/".join(walked) or "My Drive"
                raise FolderNotFoundError(
                    f"No folder named {segment!r} inside {location!r}. "
                    "Check the spelling, and confirm you consented with the "
                    "account that owns the folder."
                )
            if len(matches) > 1:
                ids = ", ".join(item["id"] for item in matches)
                raise FolderNotFoundError(
                    f"{len(matches)} folders named {segment!r} share the same "
                    f"parent ({ids}). Rename one, or target it by ID instead."
                )
            parent_id = matches[0]["id"]
            walked.append(matches[0]["name"])

        return DriveFolder(
            id=parent_id,
            name=walked[-1] if walked else "My Drive",
            path="/".join(walked) or "My Drive",
        )

    def _find_folders(self, name: str, parent_id: str) -> list[dict]:
        query = (
            f"name = '{_escape(name)}' "
            f"and mimeType = '{FOLDER_MIME}' "
            f"and '{parent_id}' in parents "
            "and trashed = false"
        )
        return list(self._list_all(query, fields="nextPageToken,files(id,name)"))

    def walk(
        self, folder: DriveFolder
    ) -> Iterator[tuple[DriveFile | None, SkippedFile | None]]:
        """Yield every file under `folder`, depth-first.

        Each item is `(file, None)` for something ingestible or `(None, skip)`
        for something intentionally ignored, so the caller can report both
        instead of silently losing files.
        """
        yield from self._walk_folder(folder.id, (folder.name,))

    def _walk_folder(
        self, folder_id: str, breadcrumbs: tuple[str, ...]
    ) -> Iterator[tuple[DriveFile | None, SkippedFile | None]]:
        query = f"'{folder_id}' in parents and trashed = false"
        subfolders: list[tuple[str, str]] = []

        for raw in self._list_all(query, fields=LIST_FIELDS):
            mime_type = raw.get("mimeType", "")
            if mime_type == FOLDER_MIME:
                subfolders.append((raw["id"], raw["name"]))
                continue

            drive_file = _to_drive_file(raw, folder_id, breadcrumbs)

            if mime_type == SHORTCUT_MIME:
                # Following shortcuts would ingest the same document twice
                # under two different paths, breaking deduplication.
                yield None, SkippedFile(drive_file, "shortcut")
                continue

            if drive_file.is_google_native and drive_file.export_mime_type is None:
                yield None, SkippedFile(
                    drive_file, f"no export format for {mime_type}"
                )
                continue

            yield drive_file, None

        for subfolder_id, subfolder_name in subfolders:
            yield from self._walk_folder(subfolder_id, breadcrumbs + (subfolder_name,))

    def _list_all(self, query: str, *, fields: str) -> Iterator[dict]:
        """Page through `files.list`, yielding raw API dictionaries."""
        page_token: str | None = None
        while True:
            response = self._execute_list(query, fields, page_token)
            yield from response.get("files", [])
            page_token = response.get("nextPageToken")
            if not page_token:
                return

    @_with_retry
    def _execute_list(self, query: str, fields: str, page_token: str | None) -> dict:
        params: dict[str, object] = {
            "q": query,
            "fields": fields,
            "pageSize": 100,
            "orderBy": "folder,name",
            "supportsAllDrives": True,
            "includeItemsFromAllDrives": True,
            "pageToken": page_token,
        }
        if self._shared_drive_id:
            params["corpora"] = "drive"
            params["driveId"] = self._shared_drive_id
        return self._service.files().list(**params).execute()

    # ── Download ─────────────────────────────────────────────────────────

    def download(self, drive_file: DriveFile) -> DownloadedFile:
        """Fetch a file's bytes, exporting Google-native documents first."""
        export_mime = drive_file.export_mime_type

        if export_mime is not None:
            if (drive_file.size_bytes or 0) > EXPORT_SIZE_LIMIT_BYTES:
                raise HttpError(
                    resp=_FakeResponse(413),
                    content=b"Google-native export exceeds the 10 MB API limit.",
                )
            request = self._service.files().export_media(
                fileId=drive_file.id, mimeType=export_mime
            )
            effective_mime = export_mime
        else:
            request = self._service.files().get_media(
                fileId=drive_file.id, supportsAllDrives=True
            )
            effective_mime = drive_file.mime_type

        content = self._stream(request)
        return DownloadedFile(
            file=drive_file,
            content=content,
            effective_mime_type=effective_mime,
            export_mime_type=export_mime,
            sha256=hashlib.sha256(content).hexdigest(),
        )

    @_with_retry
    def _stream(self, request) -> bytes:
        buffer = io.BytesIO()
        downloader = MediaIoBaseDownload(buffer, request, chunksize=1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return buffer.getvalue()


@dataclass(frozen=True, slots=True)
class _FakeResponse:
    """Minimal stand-in so a local guard can raise a real `HttpError`."""

    status: int
    reason: str = "Payload Too Large"


def _escape(value: str) -> str:
    """Escape a literal for a Drive query string."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _to_drive_file(
    raw: dict, parent_id: str, breadcrumbs: tuple[str, ...]
) -> DriveFile:
    size = raw.get("size")
    return DriveFile(
        id=raw["id"],
        name=raw.get("name", "(unnamed)"),
        mime_type=raw.get("mimeType", "application/octet-stream"),
        web_view_link=raw.get("webViewLink"),
        created_time=raw.get("createdTime"),
        modified_time=raw.get("modifiedTime"),
        size_bytes=int(size) if size is not None else None,
        md5_checksum=raw.get("md5Checksum"),
        parent_id=parent_id,
        breadcrumbs=breadcrumbs,
    )
