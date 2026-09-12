"""Read the artifacts written by the ingestion test run.

The loader's input is a directory, not a live Drive connection, which keeps
extraction and persistence independently runnable and reviewable:

    data/ingestion_test/
      manifest.jsonl        one JSON record per ingested document
      extracted/<id>.json   the same record, per document
      raw/<id>__<name>      the bytes exactly as downloaded

`manifest.jsonl` and `extracted/` hold identical payloads today, but the blocks
are read from `extracted/` because that file is the per-document artifact; the
manifest is treated as the index of which documents exist.

Raw bytes are re-hashed and checked against the SHA-256 the manifest recorded.
The hash is the loader's idempotency key and ends up in `documents`, so a raw
file that no longer matches its record means the artifact directory was edited
or truncated, and continuing would store one document's bytes under another
document's identity.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MANIFEST_NAME = "manifest.jsonl"
EXTRACTED_DIR = "extracted"
RAW_DIR = "raw"

HASH_READ_SIZE = 1024 * 1024


class ArtifactError(RuntimeError):
    """The artifact directory is missing, malformed, or inconsistent."""


@dataclass(frozen=True, slots=True)
class Artifact:
    """One ingested document as it sits on disk."""

    source: dict[str, Any]
    extraction: dict[str, Any]
    blocks: tuple[dict[str, Any], ...]
    raw_path: Path | None

    @property
    def external_id(self) -> str:
        return str(self.source["drive_file_id"])

    @property
    def sha256(self) -> str:
        return str(self.source["sha256"])

    @property
    def filename(self) -> str:
        return str(self.source["filename"])

    @property
    def stored_filename(self) -> str:
        return str(self.source.get("stored_filename") or self.filename)

    @property
    def mime_type(self) -> str:
        return str(
            self.source.get("effective_mime_type")
            or self.source.get("drive_mime_type")
            or "application/octet-stream"
        )

    @property
    def source_type(self) -> str:
        return str(self.source.get("source_type") or "google_drive")

    @property
    def folder_path(self) -> str:
        return str(self.source.get("folder_path") or "")


def read_artifacts(input_dir: Path) -> Iterator[Artifact]:
    """Yield every document recorded in the manifest, in manifest order."""
    manifest = input_dir / MANIFEST_NAME
    if not manifest.is_file():
        raise ArtifactError(
            f"No {MANIFEST_NAME} in {input_dir}. Run "
            "backend/scripts/test_gdrive_ingestion.py first."
        )

    for line_number, line in enumerate(
        manifest.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ArtifactError(
                f"{MANIFEST_NAME} line {line_number} is not valid JSON: {exc}"
            ) from exc
        yield _artifact(row, input_dir, f"{MANIFEST_NAME} line {line_number}")


def _artifact(row: dict[str, Any], input_dir: Path, origin: str) -> Artifact:
    source = row.get("source")
    if not isinstance(source, dict) or not source.get("drive_file_id"):
        raise ArtifactError(f"{origin} has no source.drive_file_id")
    if not source.get("sha256"):
        raise ArtifactError(f"{origin} has no source.sha256")

    external_id = str(source["drive_file_id"])
    blocks, extraction = _blocks_for(external_id, row, input_dir)

    return Artifact(
        source=source,
        extraction=extraction,
        blocks=blocks,
        raw_path=_raw_path(external_id, input_dir),
    )


def _blocks_for(
    external_id: str, row: dict[str, Any], input_dir: Path
) -> tuple[tuple[dict[str, Any], ...], dict[str, Any]]:
    """Prefer the per-document extraction file, falling back to the manifest."""
    path = input_dir / EXTRACTED_DIR / f"{external_id}.json"
    if not path.is_file():
        return tuple(row.get("blocks") or ()), dict(row.get("extraction") or {})

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ArtifactError(f"{path} is not valid JSON: {exc}") from exc

    recorded = (payload.get("source") or {}).get("sha256")
    if recorded and recorded != row["source"]["sha256"]:
        raise ArtifactError(
            f"{path} describes content {recorded[:12]} but the manifest expects "
            f"{row['source']['sha256'][:12]}; the artifact directory is stale. "
            "Re-run the ingestion test to regenerate it."
        )
    return tuple(payload.get("blocks") or ()), dict(payload.get("extraction") or {})


def _raw_path(external_id: str, input_dir: Path) -> Path | None:
    """Locate `raw/<id>__<name>` without reconstructing the sanitized name."""
    matches = sorted((input_dir / RAW_DIR).glob(f"{external_id}__*"))
    if not matches:
        return None
    if len(matches) > 1:
        logger.warning(
            "Several raw files match %s; using %s.", external_id, matches[0].name
        )
    return matches[0]


def file_sha256(path: Path) -> str:
    """Hash a file in bounded memory; raw documents can be large."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_READ_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def verify_raw(artifact: Artifact) -> Path:
    """Return the raw path once its bytes match the recorded hash."""
    if artifact.raw_path is None:
        raise ArtifactError(
            f"No raw file for {artifact.filename} ({artifact.external_id}). "
            "Re-run the ingestion test without --no-raw to store the bytes."
        )

    actual = file_sha256(artifact.raw_path)
    if actual != artifact.sha256:
        raise ArtifactError(
            f"{artifact.raw_path.name} hashes to {actual[:12]} but its record "
            f"says {artifact.sha256[:12]}; refusing to store mismatched bytes."
        )
    return artifact.raw_path
