-- ============================================================
-- DOMAIN: DATA SOURCE REGISTRY
-- ============================================================

CREATE TABLE data_sources (
    source_id       SERIAL PRIMARY KEY,
    source_type     VARCHAR(32) NOT NULL,           -- 'google_drive', 'gmail', 'imap'
    source_name     VARCHAR(255) NOT NULL,          -- 'Telecogresca Shared Drive'
    config          JSONB NOT NULL DEFAULT '{}',
    sync_cursor     TEXT,                           -- Opaque cursor for incremental sync
    last_sync_at    TIMESTAMPTZ,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- DOMAIN: INGESTION JOBS
-- ============================================================

CREATE TYPE ingestion_status AS ENUM (
    'pending', 'running', 'completed', 'failed', 'partial'
);

CREATE TABLE ingestion_jobs (
    job_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id       INT NOT NULL REFERENCES data_sources(source_id),
    trigger_type    VARCHAR(32) NOT NULL,
    status          ingestion_status NOT NULL DEFAULT 'pending',
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    docs_discovered INT NOT NULL DEFAULT 0,
    docs_ingested   INT NOT NULL DEFAULT 0,
    docs_skipped    INT NOT NULL DEFAULT 0,
    docs_failed     INT NOT NULL DEFAULT 0,
    error_log       JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- EXTENDING documents TABLE
-- ============================================================

ALTER TABLE documents ADD COLUMN source_id INT REFERENCES data_sources(source_id);
ALTER TABLE documents ADD COLUMN source_type VARCHAR(32) NOT NULL DEFAULT 'google_drive';
ALTER TABLE documents ADD COLUMN external_id VARCHAR(512);
ALTER TABLE documents ADD COLUMN external_modified_at TIMESTAMPTZ;
ALTER TABLE documents ADD COLUMN ingestion_job_id UUID REFERENCES ingestion_jobs(job_id);

CREATE UNIQUE INDEX idx_documents_external 
    ON documents(source_type, external_id) 
    WHERE is_deleted = FALSE;

-- ============================================================
-- DOMAIN: EMAIL METADATA
-- ============================================================

CREATE TABLE email_metadata (
    document_id     UUID PRIMARY KEY REFERENCES documents(document_id) ON DELETE CASCADE,
    message_id      VARCHAR(512) NOT NULL UNIQUE,
    thread_id       VARCHAR(255),
    subject         TEXT NOT NULL,
    sender_email    VARCHAR(255) NOT NULL,
    sender_name     VARCHAR(255),
    recipients      TEXT[] NOT NULL,
    mailing_list    VARCHAR(255),
    in_reply_to     VARCHAR(512),
    sent_at         TIMESTAMPTZ NOT NULL,
    has_attachments BOOLEAN NOT NULL DEFAULT FALSE,
    labels          TEXT[]
);

CREATE INDEX idx_email_thread ON email_metadata(thread_id);
CREATE INDEX idx_email_sender ON email_metadata(sender_email);
CREATE INDEX idx_email_sent ON email_metadata(sent_at);
CREATE INDEX idx_email_list ON email_metadata(mailing_list);

-- ============================================================
-- EXTENDING document_chunks TABLE
-- ============================================================

ALTER TABLE document_chunks ADD COLUMN token_count INT NOT NULL DEFAULT 0;
ALTER TABLE document_chunks ADD COLUMN section_heading TEXT;
ALTER TABLE document_chunks ADD COLUMN cleaning_rules_applied TEXT[];
