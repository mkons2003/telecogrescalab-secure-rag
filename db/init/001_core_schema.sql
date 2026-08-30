-- Required for gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ============================================================
-- DOMAIN: AUTHENTICATION & RBAC
-- ============================================================

CREATE TABLE roles (
    role_id     SERIAL PRIMARY KEY,
    role_name   VARCHAR(64) NOT NULL UNIQUE,
    description TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE users (
    user_id       SERIAL PRIMARY KEY,
    email         VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    full_name     VARCHAR(255) NOT NULL,
    role_id       INT NOT NULL REFERENCES roles(role_id),
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE document_tags (
    tag_id   SERIAL PRIMARY KEY,
    tag_name VARCHAR(64) NOT NULL UNIQUE
);

CREATE TABLE role_permissions (
    role_id INT NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE,
    tag_id  INT NOT NULL REFERENCES document_tags(tag_id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, tag_id)
);

-- ============================================================
-- DOMAIN: DOCUMENT REGISTRY & LINEAGE
-- ============================================================

CREATE TABLE documents (
    document_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    filename       VARCHAR(512) NOT NULL,
    mime_type      VARCHAR(128) NOT NULL,
    source_uri     TEXT NOT NULL,
    minio_key      TEXT,
    tag_id         INT NOT NULL REFERENCES document_tags(tag_id),
    chunk_count    INT NOT NULL DEFAULT 0,
    file_hash_sha256 VARCHAR(64) NOT NULL,
    ingested_by    INT REFERENCES users(user_id),
    ingested_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_deleted     BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE document_chunks (
    chunk_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id    UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    chunk_index    INT NOT NULL,
    chunk_text     TEXT NOT NULL,
    char_count     INT NOT NULL,
    qdrant_point_id UUID NOT NULL UNIQUE,
    embedding_model VARCHAR(128) NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (document_id, chunk_index)
);

-- ============================================================
-- DOMAIN: AUDIT LOGS
-- ============================================================

CREATE TABLE audit_logs (
    log_id          BIGSERIAL PRIMARY KEY,
    user_id         INT NOT NULL REFERENCES users(user_id),
    action          VARCHAR(64) NOT NULL,
    query_text      TEXT,
    chunks_returned UUID[],
    pii_entities_masked JSONB,
    response_status VARCHAR(32) NOT NULL,
    ip_address      INET,
    user_agent      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Note: In a real environment, we'd use REVOKE to ensure append-only
-- REVOKE UPDATE, DELETE ON audit_logs FROM app_user;

-- ============================================================
-- INDEXES
-- ============================================================
CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_role ON users(role_id);
CREATE INDEX idx_documents_tag ON documents(tag_id);
CREATE INDEX idx_documents_ingested ON documents(ingested_at);
CREATE INDEX idx_chunks_document ON document_chunks(document_id);
CREATE INDEX idx_chunks_qdrant ON document_chunks(qdrant_point_id);
CREATE INDEX idx_audit_user ON audit_logs(user_id);
CREATE INDEX idx_audit_created ON audit_logs(created_at);
CREATE INDEX idx_audit_action ON audit_logs(action);
