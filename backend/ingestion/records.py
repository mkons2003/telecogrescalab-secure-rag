"""The ingestion record: extraction output shaped for the database schema.

This is the contract between extraction and everything downstream. Each field
maps to a specific column, so the loader in Phase 2 is a straight insert with
no reinterpretation:

| Record field                     | Destination                              |
| :------------------------------- | :--------------------------------------- |
| `source.drive_file_id`           | `documents.external_id`                  |
| `source.source_uri`              | `documents.source_uri`                   |
| `source.sha256`                  | `documents.file_hash_sha256`             |
| `source.modified_time`           | `documents.external_modified_at`         |
| `source.effective_mime_type`     | `documents.mime_type`                    |
| `blocks[].heading`               | `document_chunks.section_heading`        |
| `blocks[].locator`               | citation payload in the Qdrant point     |
| `source.folder_path`             | tag inference input (see Phase 2)        |

`source_type` is fixed to `google_drive` to match the unique index on
`(source_type, external_id)`, which is what makes re-runs idempotent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from ingestion.extraction.models import ExtractedDocument
from ingestion.gdrive.models import DownloadedFile


@dataclass(frozen=True, slots=True)
class IngestionRecord:
    """One document, fully traceable back to its Drive origin."""

    source: dict[str, Any]
    extraction: dict[str, Any]
    blocks: tuple[dict[str, Any], ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "extraction": self.extraction,
            "blocks": list(self.blocks),
        }


def build_record(
    downloaded: DownloadedFile, extracted: ExtractedDocument
) -> IngestionRecord:
    drive_file = downloaded.file

    source = {
        "source_type": "google_drive",
        "drive_file_id": drive_file.id,
        "filename": drive_file.name,
        "stored_filename": downloaded.suggested_filename,
        "drive_mime_type": drive_file.mime_type,
        "effective_mime_type": downloaded.effective_mime_type,
        "export_mime_type": downloaded.export_mime_type,
        "source_uri": drive_file.source_uri,
        "web_view_link": drive_file.web_view_link,
        "folder_path": drive_file.folder_path,
        "breadcrumbs": list(drive_file.breadcrumbs),
        "parent_folder_id": drive_file.parent_id,
        "created_time": drive_file.created_time,
        "modified_time": drive_file.modified_time,
        "size_bytes": drive_file.size_bytes,
        "drive_md5_checksum": drive_file.md5_checksum,
        "sha256": downloaded.sha256,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }

    extraction = {
        "backend": extracted.backend,
        "block_count": len(extracted.blocks),
        "char_count": extracted.char_count,
        "warnings": list(extracted.warnings),
    }

    return IngestionRecord(
        source=source,
        extraction=extraction,
        blocks=tuple(block.as_dict() for block in extracted.blocks),
    )
