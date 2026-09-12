"""MinIO: the raw bytes, exactly as they were downloaded.

Keys are content-addressed — `<source>/<hh>/<sha256>/<filename>` — which is what
makes storing idempotent. Re-running the loader over unchanged artifacts
recomputes the same key, finds the object already there, and uploads nothing.
Two Drive files with identical content collapse onto one object, and an edited
document lands beside its previous version rather than overwriting it, so the
`documents.file_hash_sha256` recorded for an earlier extraction still resolves to
the bytes it was taken from.

The first two hex characters shard the namespace, keeping any single prefix
listing small once the corpus grows.

Nothing here is ever exposed through MCP. Raw PDFs and EMLs carry unmasked PII
and original attachments; `mcp_server/resources/catalog.py` documents why they
stay behind the loader and any future re-processing path.
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# S3 object metadata must be ASCII, and Catalan filenames are not, so the
# filename is carried by the key alone.
ASCII_METADATA_KEYS = ("drive-file-id", "sha256")


class ObjectStoreError(RuntimeError):
    """The object store could not be reached or written to."""


def object_key(*, source_type: str, sha256: str, filename: str) -> str:
    """Derive the deterministic, content-addressed key for a raw file."""
    if len(sha256) < 8:
        raise ValueError(f"sha256 {sha256!r} is too short to build a key")
    safe = filename.replace("/", "_").lstrip(".") or "unnamed"
    return f"{source_type}/{sha256[:2]}/{sha256}/{safe}"


class RawObjectStore:
    """Stores raw documents in a single bucket, skipping what is already there."""

    def __init__(self, client, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    @property
    def bucket(self) -> str:
        return self._bucket

    @classmethod
    def from_settings(cls, settings) -> RawObjectStore:
        import boto3
        from botocore.config import Config

        endpoint = settings.minio_endpoint
        if "://" not in endpoint:
            endpoint = f"http://{endpoint}"

        client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=settings.minio_user,
            aws_secret_access_key=settings.minio_password,
            # MinIO serves buckets as path segments, not as DNS subdomains, and
            # signs with SigV4. Both must be set explicitly or requests to a
            # local endpoint are addressed as `http://bucket.localhost`.
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
            region_name="us-east-1",
        )
        return cls(client, settings.minio_bucket)

    def ensure_bucket(self) -> None:
        """Create the bucket when missing; tolerate a concurrent creation."""
        # BotoCoreError, not just ClientError: an unreachable endpoint raises
        # EndpointConnectionError, which is not an HTTP error at all and would
        # otherwise escape as a bare traceback.
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self._client.head_bucket(Bucket=self._bucket)
            return
        except ClientError as exc:
            if _status(exc) not in (403, 404):
                raise ObjectStoreError(
                    f"Cannot reach bucket {self._bucket!r}: {exc}"
                ) from exc
        except BotoCoreError as exc:
            raise ObjectStoreError(f"Cannot reach the object store: {exc}") from exc

        try:
            self._client.create_bucket(Bucket=self._bucket)
            logger.info("Created bucket %s.", self._bucket)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code not in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                raise ObjectStoreError(
                    f"Cannot create bucket {self._bucket!r}: {exc}"
                ) from exc
        except BotoCoreError as exc:
            raise ObjectStoreError(
                f"Cannot create bucket {self._bucket!r}: {exc}"
            ) from exc

    def exists(self, key: str) -> bool:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
            return True
        except ClientError as exc:
            if _status(exc) == 404:
                return False
            raise ObjectStoreError(f"Cannot inspect {key!r}: {exc}") from exc
        except BotoCoreError as exc:
            raise ObjectStoreError(f"Cannot inspect {key!r}: {exc}") from exc

    def put_if_absent(
        self,
        key: str,
        path: Path,
        *,
        content_type: str,
        metadata: dict[str, str] | None = None,
    ) -> bool:
        """Upload unless the key is already present. True when bytes were sent."""
        if self.exists(key):
            logger.debug("Object %s already stored; skipping upload.", key)
            return False

        from botocore.exceptions import BotoCoreError, ClientError

        try:
            with path.open("rb") as handle:
                self._client.put_object(
                    Bucket=self._bucket,
                    Key=key,
                    Body=handle,
                    ContentType=content_type,
                    Metadata=_ascii_metadata(metadata or {}),
                )
        except (BotoCoreError, ClientError) as exc:
            raise ObjectStoreError(f"Cannot store {key!r}: {exc}") from exc
        return True


def _ascii_metadata(metadata: dict[str, str]) -> dict[str, str]:
    """Keep only the metadata S3 can carry, dropping anything non-ASCII."""
    clean: dict[str, str] = {}
    for key, value in metadata.items():
        if key in ASCII_METADATA_KEYS and value.isascii():
            clean[key] = value
    return clean


def _status(exc) -> int:
    return int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0))
