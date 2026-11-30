-- ============================================================
-- DOMAIN: EMAIL + MULTIPLE TAGS
-- Additive. A document may be readable by every section that received it.
-- documents.tag_id stays the original classification. document_tag_links is
-- the set actually enforced. Rows with no links keep the single-tag check.
-- ============================================================

CREATE TABLE IF NOT EXISTS document_tag_links (
    document_id UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    tag_id      INT NOT NULL REFERENCES document_tags(tag_id) ON DELETE CASCADE,
    PRIMARY KEY (document_id, tag_id)
);

INSERT INTO document_tag_links (document_id, tag_id)
SELECT document_id, tag_id FROM documents
ON CONFLICT DO NOTHING;

ALTER TABLE documents ADD COLUMN IF NOT EXISTS text_fingerprint VARCHAR(64);

COMMENT ON COLUMN documents.text_fingerprint IS
    'SHA-256 of the normalized extracted text. Used to recognize the same '
    'attachment exported in a different file format, without storing the text.';

CREATE INDEX IF NOT EXISTS idx_documents_fingerprint
    ON documents(text_fingerprint)
    WHERE text_fingerprint IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_documents_hash
    ON documents(file_hash_sha256);

-- Who appears in a signature, and the role they held between two dates.
-- Phone numbers and postal addresses are deliberately not stored.
CREATE TABLE IF NOT EXISTS people (
    person_id    SERIAL PRIMARY KEY,
    email        VARCHAR(255) NOT NULL,
    display_name VARCHAR(255),
    role_title   VARCHAR(255) NOT NULL DEFAULT '',
    first_seen   TIMESTAMPTZ,
    last_seen    TIMESTAMPTZ,
    UNIQUE (email, role_title)
);

-- An attachment that is already a document (Drive or a previous mail) is
-- linked, not stored again. Tags of the message are added to the document.
CREATE TABLE IF NOT EXISTS email_document_links (
    message_document_id    UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    attachment_document_id UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    filename               VARCHAR(512) NOT NULL DEFAULT '',
    PRIMARY KEY (message_document_id, attachment_document_id)
);
