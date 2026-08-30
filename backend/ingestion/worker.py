"""Ingestion worker entrypoint.

Phase 2 will wire Google Drive / Gmail connectors, cleaners, chunking,
embeddings, and storage (PostgreSQL, Qdrant, MinIO). This module is a
placeholder so the Docker image has a valid command.
"""

from __future__ import annotations


def main() -> None:
    print(
        "TelecogRescaLab ingestion worker: pipeline not implemented yet. "
        "See README.md Phase 2."
    )


if __name__ == "__main__":
    main()
