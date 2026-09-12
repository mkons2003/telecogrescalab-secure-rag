"""Typed records for Drive discovery and download.

Every field here exists to answer "where exactly did this text come from?"
later in the pipeline. `DriveFile.breadcrumbs` keeps the folder chain, and
`DownloadedFile.sha256` is the integrity anchor that maps to
`documents.file_hash_sha256` in PostgreSQL.
"""

from __future__ import annotations

from dataclasses import dataclass

GOOGLE_NATIVE_PREFIX = "application/vnd.google-apps."
FOLDER_MIME = "application/vnd.google-apps.folder"
SHORTCUT_MIME = "application/vnd.google-apps.shortcut"

# Google-native files have no bytes to download; they must be exported to a
# concrete format first. Presentations and drawings go through PDF because it
# preserves their layout better than any text export.
EXPORT_MIME_TYPES: dict[str, str] = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ),
    "application/vnd.google-apps.presentation": "application/pdf",
    "application/vnd.google-apps.drawing": "application/pdf",
}

EXPORT_EXTENSIONS: dict[str, str] = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/pdf": ".pdf",
}


@dataclass(frozen=True, slots=True)
class DriveFolder:
    """A folder resolved from a human-readable path."""

    id: str
    name: str
    path: str


@dataclass(frozen=True, slots=True)
class DriveFile:
    """Drive metadata for one file, plus where it sits in the folder tree."""

    id: str
    name: str
    mime_type: str
    web_view_link: str | None
    created_time: str | None
    modified_time: str | None
    size_bytes: int | None
    md5_checksum: str | None
    parent_id: str | None
    breadcrumbs: tuple[str, ...]

    @property
    def folder_path(self) -> str:
        return "/".join(self.breadcrumbs)

    @property
    def is_google_native(self) -> bool:
        return self.mime_type.startswith(GOOGLE_NATIVE_PREFIX)

    @property
    def export_mime_type(self) -> str | None:
        return EXPORT_MIME_TYPES.get(self.mime_type)

    @property
    def source_uri(self) -> str:
        """Stable, clickable pointer back to the original document."""
        return self.web_view_link or f"https://drive.google.com/file/d/{self.id}/view"


@dataclass(frozen=True, slots=True)
class DownloadedFile:
    """Bytes fetched for a `DriveFile`, with the format they arrived in."""

    file: DriveFile
    content: bytes
    effective_mime_type: str
    export_mime_type: str | None
    sha256: str

    @property
    def suggested_filename(self) -> str:
        """Filename that matches the bytes, not the Drive-native type."""
        if self.export_mime_type is None:
            return self.file.name
        extension = EXPORT_EXTENSIONS.get(self.export_mime_type, "")
        if extension and not self.file.name.lower().endswith(extension):
            return f"{self.file.name}{extension}"
        return self.file.name
