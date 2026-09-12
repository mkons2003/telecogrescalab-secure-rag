# Loading the Ingestion Artifacts into the Stack

`backend/scripts/test_gdrive_ingestion.py` reads Google Drive and writes local
files. `backend/scripts/load_ingested_data.py` takes those files and persists
them into the three stores, each of which owns one part of a document:

| Artifact | Store | What is written |
| :--- | :--- | :--- |
| `raw/<id>__<name>` | MinIO | The exact downloaded bytes, under a content-addressed key |
| `manifest.jsonl` | PostgreSQL | `documents` registry row, RBAC tag, `ingestion_jobs` counters |
| `extracted/<id>.json` | PostgreSQL + Qdrant | Chunk text and locators in `document_chunks`; one vector per chunk in Qdrant |

Running it twice does not produce two of anything. Re-running is in fact the
supported way to repair a load that failed halfway.

## Prerequisites

1. **The three services** reachable at the addresses in `.env`:

   ```bash
   docker compose up -d postgres qdrant minio
   ```

2. **Schema migration 004 applied** (see below).

3. **An embedding key** in `.env`, unless you use the offline model:

   ```
   OPENAI_API_KEY=sk-...
   ```

## Apply the schema migration

`db/init/004_loader_schema.sql` is additive: it extends the tables from
`001`–`003` rather than replacing them. It adds the idempotency markers
(`documents.vectors_indexed_at`, `documents.embedding_model`), chunk citation
locators (`document_chunks.source_locators`), a natural key on `data_sources`,
and seeds the tag vocabulary `public` / `internal` / `restricted`.

**Fresh database** — nothing to do. Everything in `db/init/` runs automatically
on first start, in filename order.

**Existing database** — apply it once:

```powershell
docker compose exec -T postgres psql -U app_user -d telecogrescalab < db\init\004_loader_schema.sql
```

The migration is not idempotent (`ALTER TABLE ... ADD COLUMN` fails on a second
run). That is deliberate: a failed re-application is a clear signal, whereas
`IF NOT EXISTS` everywhere would hide a database that is not in the state you
think it is.

Seeding a tag *name* grants no access. Read access comes only from
`role_permissions`, which stays empty until an administrator grants a role a
tag — so every document loaded before that grant is readable by nobody.

## Run it

Dry run first. It reads and chunks everything, reports what it would do, and
touches no store:

```powershell
.\.venv\Scripts\python.exe backend\scripts\load_ingested_data.py --dry-run
```

Then the real run:

```powershell
.\.venv\Scripts\python.exe backend\scripts\load_ingested_data.py
```

```
Documents read    12
Loaded            12
Skipped           0
Failed            0
Chunks indexed    148
Objects uploaded  12
Embedding model   text-embedding-3-small
Qdrant collection telecogresca_chunks
```

The same numbers, plus a per-document row, are written to
`data/ingestion_test/load_summary.json`.

| Flag | Effect |
| :--- | :--- |
| `--dry-run` | Read and chunk, report, write nothing |
| `--input-dir PATH` | Artifact directory (default `INGEST_OUTPUT_DIR`) |
| `--tag NAME` | Force one RBAC tag for the whole run, overriding folder rules |
| `--reclassify` | Allow the resolved tag to replace a tag already stored |
| `--embedding-model NAME` | Override `EMBEDDING_MODEL` for this run |
| `--limit N` | Stop after N documents |
| `--force` | Re-embed and re-upsert even when nothing changed |
| `--verbose` | Debug logging |

Exit codes: `0` success, `1` some documents failed (the rest were loaded),
`2` the artifact directory is missing or malformed, `3` a configuration problem
(unreachable store, unknown tag, bad rule) — nothing was written.

## What "idempotent" means here

The three stores cannot share a transaction, so the write *order* is what makes
every intermediate state recoverable:

1. Raw bytes to MinIO, under `<source>/<hh>/<sha256>/<filename>`. Since the key
   is derived from the content, an unchanged file resolves to a key that already
   exists and nothing is uploaded.
2. The registry row and chunk text to PostgreSQL, in one transaction. The same
   statement clears `vectors_indexed_at`, marking the document *not searchable*.
3. Vectors to Qdrant, under point ids derived (UUIDv5) from the document id and
   chunk index, so a repeat overwrites instead of duplicating. Points left over
   from a longer previous version are then pruned.
4. Only now is `vectors_indexed_at` set.

A crash at any step leaves the document marked stale, and a plain re-run redoes
it. The opposite order — marking first, indexing after — would let a crash
record a document as searchable when its vectors were never written.

A document is skipped only when *all* of these hold: same SHA-256, vectors
confirmed indexed, built by the model this run would use, a raw object recorded,
and at least one chunk. Anything less means part of the load is missing, and
skipping would leave it missing permanently.

Consequences worth knowing:

- **Edited in Drive** → new hash → re-stored, re-chunked, re-embedded. If the new
  version has fewer chunks, the extra tail is deleted from Qdrant so the old text
  cannot be retrieved.
- **Changed `EMBEDDING_MODEL`** → every document is re-embedded, because vectors
  from different models are not comparable. Changing the *width* is refused
  instead: a collection holds one width, and recreating it would silently discard
  everything already indexed. Use a new `QDRANT_COLLECTION`.
- **Deleted from Drive** → this loader does not remove it. Reconciling deletions
  against `documents.is_deleted` is a separate job.

## How a document gets its RBAC tag

`documents.tag_id` is the only thing standing between a document and a role that
should not read it, so tag resolution fails *closed*. In order of precedence:

1. `--tag NAME`, for a batch whose classification the operator knows.
2. `INGEST_TAG_RULES`, matching a Drive folder name in the document's path to a
   tag; first match wins:

   ```
   INGEST_TAG_RULES=actes=internal,cartells=public
   ```

3. `INGEST_DEFAULT_TAG` (default `restricted`) when no rule matches.

Two guards on top of that:

- **The tag must already exist** in `document_tags`. The whole policy is checked
  before anything is written, so a typo aborts with exit code `3` rather than
  inventing a classification no role has been granted and no administrator knows
  to review.
- **A document already tagged is never silently reclassified.** Widening a tag
  grants read access to every role holding it, so the loader keeps the stored tag
  and logs a warning. `--reclassify` is required to change it.

## What Qdrant holds, and what it does not

The payload is five fields — `chunk_id`, `document_id`, `chunk_index`, `tag`,
`source_type` — and nothing human-readable. No text, heading, filename, or
folder path.

Qdrant has no per-caller authorization of its own: anything that can reach the
collection can read every payload in it. Keeping the payload opaque means an
exposed port leaks which classifications exist and how many chunks there are,
not the association's minutes. Retrieval resolves `chunk_id` against
`document_chunks` to get the text and `source_locators` for the citation, which
it must read anyway, so mirroring content into the payload would widen the
exposure while saving no work.

`tag`, `document_id`, `source_type`, and `chunk_index` carry payload indexes.
Every search is pre-filtered by the caller's granted tags (INV-1); without an
index on `tag` that filter is evaluated by scanning, which makes the secure path
the slow path — exactly the pressure that leads someone to "temporarily" drop the
filter.

## Chunking

A chunk is an ordered run of *whole* extracted blocks, up to `CHUNK_MAX_TOKENS`
(default 512) with `CHUNK_OVERLAP_TOKENS` (default 64) of overlap. Keeping block
boundaries intact is what lets `source_locators` stay exact: a citation can name
the page or section a sentence came from, rather than a character offset into a
flattened string. A single block larger than the budget is split further, and
each piece keeps its parent locator plus its part number.

Tokens are counted with `tiktoken` (`cl100k_base`), falling back to a
characters-per-token estimate if the encoding is unavailable.

## Verify what landed

```powershell
docker compose exec postgres psql -U app_user -d telecogrescalab -c ^
  "SELECT d.filename, t.tag_name, d.chunk_count, d.vectors_indexed_at IS NOT NULL AS indexed FROM documents d JOIN document_tags t ON t.tag_id = d.tag_id WHERE NOT d.is_deleted ORDER BY d.ingested_at;"

curl http://localhost:6333/collections/telecogresca_chunks
```

`indexed` false on any row means that document's vectors are missing or stale;
re-run the loader and it will be redone.

The MinIO console is at <http://localhost:9001>; objects are under the
`telecogrescalab-raw` bucket.

## Running without an embedding API

For exercising the pipeline offline — no key, no network, no cost — there is an
explicit non-semantic model:

```powershell
.\.venv\Scripts\python.exe backend\scripts\load_ingested_data.py --embedding-model deterministic-sha256
```

Vectors are derived from a hash of the text: reproducible, and useless for
semantic search. It is never selected implicitly and logs a warning on every
run. Because `documents.embedding_model` records which model produced the
vectors, switching back to a real model re-embeds everything automatically.

## Troubleshooting

| Symptom | Cause and fix |
| :--- | :--- |
| `Unknown document tag(s): '...'` (exit 3) | The tag is not in `document_tags`. Check the spelling, or apply migration 004 if the vocabulary was never seeded. |
| `No manifest.jsonl in ...` (exit 2) | Run `test_gdrive_ingestion.py` first, or point `--input-dir` at the right directory. |
| `Collection '...' holds N-dimensional vectors but this run produces M` | The embedding model or `EMBEDDING_DIMENSIONS` changed. Use a new `QDRANT_COLLECTION`, or drop the old one deliberately. |
| `... hashes to X but its record says Y` | A raw file changed after extraction. Re-run the ingestion test to regenerate the directory. |
| `... describes content X but the manifest expects Y` | `extracted/` and `manifest.jsonl` disagree — a partially overwritten directory. Regenerate it. |
| `Cannot reach the object store` | `docker compose up -d minio`, and check `MINIO_ENDPOINT`. |
| `Cannot reach the vector store to inspect ...` | `docker compose up -d qdrant`, and check `QDRANT_HOST` / `QDRANT_PORT`. |
| `Cannot connect to PostgreSQL at ...` | `docker compose up -d postgres`, and check `POSTGRES_*` / `PG_PASSWORD`. |
| Everything reports `skipped` | Nothing changed since the last run — that is the intended result. Use `--force` to re-embed anyway. |
| `... stays tagged 'x' (rules resolved 'y')` | The document was already classified. Pass `--reclassify` if the new tag is really intended. |
