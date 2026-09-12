"""Deterministic identifiers for chunks and their vectors.

Both stores need an id chosen *before* either write happens: PostgreSQL records
`qdrant_point_id` and Qdrant's payload carries `chunk_id`, so neither can wait
for the other to assign one. Deriving both from the document id and the chunk
index (UUIDv5, so the derivation is stable and collision-resistant) gives a
re-run the same ids as the first run, which is what turns "insert" into "upsert"
in Qdrant and lets a partial load be repaired by simply running it again.

Chunk and point keep separate ids on purpose. `document_chunks.chunk_id` is the
handle an MCP caller passes to `get_document_chunk`, and it is checked against
the caller's tags; the point id is internal to the vector store. Reusing one
value for both would make a leaked point id a valid chunk handle.
"""

from __future__ import annotations

import uuid

# Fixed namespace for this project, so derivations never collide with UUIDv5
# values generated elsewhere.
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://telecogresca.upc.edu/secure-rag")


def chunk_id(document_id: uuid.UUID | str, chunk_index: int) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"chunk:{document_id}:{chunk_index}")


def point_id(document_id: uuid.UUID | str, chunk_index: int) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"point:{document_id}:{chunk_index}")
