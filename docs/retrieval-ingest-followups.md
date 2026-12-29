# Retrieval follow-ups that need ingestion changes

These improve search stability but were **not** done in the standalone-ask
retrieval pass. Do them as a separate ingest/backfill job on Estornell.

## 1. Persist `folder_year` (and optional section path) on `documents`

Drive already walks year folders (`ingestion/gdrive/filters.py::folder_year`).
Today retrieval infers the year from the filename only, so an acta named
`Reunió Música.docx` inside `…/2025/musica/` is invisible to year filters.

- Add nullable `folder_year INT` (and optionally `source_folder_path TEXT`) to
  `documents`.
- Fill it in the Drive walker / load pipeline.
- Backfill from `source_uri` / known path when possible; leave NULL otherwise.
- Retrieval can then prefer `folder_year = preferred` instead of
  `filename ILIKE '%2025%'`.

## 2. Sheet / document summary chunks

Spreadsheet rows are one chunk each. A lineup question needs every
`OPCIÓ FINAL` row. Sibling expansion mitigates this at query time, but a
**summary chunk per sheet** (e.g. one line listing every OPCIÓ FINAL artist)
would make recall cheap and stable.

- Emit after sheet extraction in `ingestion/chunking` or the spreadsheet
  extractor.
- Especially for sheets named like `Opcions cartell`, `Horaris*`.

## 3. Opaque year on the Qdrant payload (optional)

Payload policy stays: **no text, no filename**. An integer `folder_year` is
opaque metadata, similar to `tag`, and would let hybrid search pre-filter by
edition without a Postgres round-trip.

- Justify against the opaque-payload policy before shipping.
- Requires re-upsert / backfill of points; do not reindex the whole Drive
  casually.

## 4. Image-only posters

If the public “cartell” is only a PNG/PDF without extractable text, RAG cannot
answer the lineup from that file. Prefer the operational sources already
indexed (`Música YYYY.xlsx`, nota de premsa, horaris). OCR is out of scope
until those sources are insufficient.
