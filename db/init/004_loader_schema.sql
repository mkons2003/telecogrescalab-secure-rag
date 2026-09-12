-- ============================================================
-- DOMAIN: PERSISTENCE LOADER
-- Additive migration for backend/scripts/load_ingested_data.py.
-- Tables from 001/002/003 are extended, never replaced.
-- ============================================================

-- ------------------------------------------------------------
-- IDEMPOTENCY MARKERS
-- ------------------------------------------------------------

-- The loader writes to three stores that cannot share a transaction: MinIO,
-- PostgreSQL, and Qdrant. `file_hash_sha256` alone cannot tell a re-run
-- whether the expensive half already finished, because the row is committed
-- before the vectors are upserted. If Qdrant fails after that commit, an
-- unchanged hash would make the next run skip the document and leave it
-- permanently unsearchable.
--
-- These two columns record what is *currently indexed*, so the skip decision
-- reads "same bytes, same model, vectors confirmed" instead of just "same
-- bytes". They are deliberately denormalized from document_chunks so the
-- decision costs one row read per document.
ALTER TABLE documents ADD COLUMN vectors_indexed_at TIMESTAMPTZ;
ALTER TABLE documents ADD COLUMN embedding_model VARCHAR(128);

COMMENT ON COLUMN documents.vectors_indexed_at IS
    'Set only after the Qdrant upsert for this document succeeded. NULL means '
    'the vectors are missing or stale, so the next load must redo them.';

-- ------------------------------------------------------------
-- CHUNK TRACEABILITY
-- ------------------------------------------------------------

-- Which extracted blocks a chunk was built from, as the list of `locator`
-- objects produced by the extraction layer (PDF page, DOCX paragraph, ODT
-- element, spreadsheet sheet).
--
-- Citations are rendered from here, not from the Qdrant payload. The payload is
-- deliberately limited to identifiers and the RBAC tag, because a vector store
-- that anyone reaching the port can read is the wrong place to keep anything
-- human-readable.
ALTER TABLE document_chunks ADD COLUMN source_locators JSONB;

COMMENT ON COLUMN document_chunks.source_locators IS
    'Ordered locators of the extracted blocks this chunk covers, for citation '
    'down to the page or section.';

-- ------------------------------------------------------------
-- DATA SOURCE IDENTITY
-- ------------------------------------------------------------

-- data_sources was created without a natural key, so a re-run had no way to
-- find "the same source again" and would append a duplicate row every time.
CREATE UNIQUE INDEX idx_data_sources_identity
    ON data_sources(source_type, source_name);

-- ------------------------------------------------------------
-- DOCUMENT TAG VOCABULARY
-- ------------------------------------------------------------

-- documents.tag_id is NOT NULL, so a tag must exist before anything can be
-- loaded. Seeding the vocabulary here keeps the loader from inventing tags at
-- runtime: a typo would otherwise create a brand-new classification silently.
--
-- Seeding a *name* grants nothing. Read access is decided exclusively by
-- role_permissions, which stays empty until an administrator grants a role a
-- tag, so every document loaded before that is unreadable by everyone.
INSERT INTO document_tags (tag_name) VALUES
    ('public'),      -- publishable material: posters, public announcements
    ('internal'),    -- ordinary association business: minutes, planning
    ('restricted')   -- default for anything unclassified; grant sparingly
ON CONFLICT (tag_name) DO NOTHING;
