"""Fixtures shared by the loader tests.

The fakes here stand in only for MinIO, whose four S3 calls are not what needs
proving. Qdrant runs in its real in-process local mode, and PostgreSQL is a real
server when one is reachable (see `test_loading_integration.py`).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

RAW_BYTES = b"Acta de l'assemblea: s'aprova el pressupost anual de la barra.\n"


def _client_error(status: int):
    from botocore.exceptions import ClientError

    return ClientError(
        {
            "Error": {"Code": str(status)},
            "ResponseMetadata": {"HTTPStatusCode": status},
        },
        "op",
    )


class FakeS3:
    """The four S3 operations `RawObjectStore` uses.

    Arguments keep boto3's capitalised names, because the store calls them as
    keywords and a rename here would hide a mismatch with the real client.
    """

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.buckets: set[str] = set()
        self.put_calls = 0
        self.last_metadata: dict[str, str] = {}

    def head_bucket(self, Bucket):
        if Bucket not in self.buckets:
            raise _client_error(404)

    def create_bucket(self, Bucket):
        self.buckets.add(Bucket)

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise _client_error(404)

    def put_object(self, Bucket, Key, Body, ContentType, Metadata):
        self.put_calls += 1
        self.last_metadata = dict(Metadata)
        self.objects[Key] = Body.read()


@pytest.fixture
def fake_s3() -> FakeS3:
    return FakeS3()


@pytest.fixture
def raw_store(fake_s3: FakeS3):
    from ingestion.loading.minio_store import RawObjectStore

    store = RawObjectStore(fake_s3, "telecogrescalab-raw-test")
    store.ensure_bucket()
    return store


@pytest.fixture
def qdrant():
    """A real Qdrant client in local (in-process) mode."""
    from qdrant_client import QdrantClient

    client = QdrantClient(location=":memory:")
    yield client
    client.close()


@pytest.fixture
def write_artifacts():
    """Write a `data/ingestion_test`-shaped directory and return its path."""

    def write(
        root: Path,
        *,
        external_id: str = "d-1",
        filename: str = "Acta 2026-01.pdf",
        folder_path: str = "marti/actes",
        blocks: list[dict] | None = None,
        raw: bytes | None = RAW_BYTES,
        sha256: str | None = None,
    ) -> Path:
        (root / "extracted").mkdir(parents=True, exist_ok=True)
        (root / "raw").mkdir(parents=True, exist_ok=True)

        digest = sha256 or hashlib.sha256(raw or b"").hexdigest()
        payload = {
            "source": {
                "source_type": "google_drive",
                "drive_file_id": external_id,
                "filename": filename,
                "stored_filename": filename,
                "drive_mime_type": "application/pdf",
                "effective_mime_type": "application/pdf",
                "export_mime_type": None,
                "source_uri": f"https://drive.google.com/file/d/{external_id}/view",
                "web_view_link": None,
                "folder_path": folder_path,
                "breadcrumbs": folder_path.split("/"),
                "parent_folder_id": "f-1",
                "created_time": "2026-01-01T00:00:00.000Z",
                "modified_time": "2026-01-02T00:00:00.000Z",
                "size_bytes": len(raw or b""),
                "drive_md5_checksum": None,
                "sha256": digest,
                "retrieved_at": "2026-01-03T00:00:00+00:00",
            },
            "extraction": {
                "backend": "pdfplumber",
                "block_count": len(blocks or []),
                "char_count": sum(len(b["text"]) for b in (blocks or [])),
                "warnings": [],
            },
            "blocks": blocks
            if blocks is not None
            else [
                {
                    "order": 0,
                    "text": "S'aprova el pressupost anual de la barra.",
                    "char_count": 40,
                    "heading": "Punt 1. Pressupost",
                    "locator": {"page": 1},
                }
            ],
        }

        with (root / "manifest.jsonl").open("a", encoding="utf-8") as manifest:
            manifest.write(json.dumps(payload, ensure_ascii=False) + "\n")
        (root / "extracted" / f"{external_id}.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
        if raw is not None:
            (root / "raw" / f"{external_id}__{filename}").write_bytes(raw)
        return root

    return write
