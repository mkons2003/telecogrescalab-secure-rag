-- ============================================================
-- DOMAIN: MCP AUTHORIZATION
-- Additive migration. Tables from 001/002 are extended, never replaced.
-- ============================================================

-- OAuth scopes this MCP resource server publishes. Scopes gate which tool a
-- caller may invoke; document access stays governed by role_permissions.
CREATE TABLE mcp_scopes (
    scope_name  VARCHAR(64) PRIMARY KEY,
    description TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO mcp_scopes (scope_name, description) VALUES
    ('rag:search',        'Search authorized chunks via pre-filtered ANN retrieval'),
    ('rag:read_document', 'Read chunk text and document registry metadata'),
    ('rag:list_sources',  'List ingestion sources and job counters'),
    ('rag:admin',         'Operational visibility over ingestion internals');

CREATE TABLE role_mcp_scopes (
    role_id    INT NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE,
    scope_name VARCHAR(64) NOT NULL REFERENCES mcp_scopes(scope_name) ON DELETE CASCADE,
    PRIMARY KEY (role_id, scope_name)
);

-- Registry of MCP clients (LLM hosts / agents) permitted to reach this server.
-- The authorization server issues the tokens; this table is the local record
-- used for audit attribution and for revoking a client without touching the IdP.
CREATE TABLE mcp_clients (
    client_id    VARCHAR(255) PRIMARY KEY,
    display_name VARCHAR(255) NOT NULL,
    description  TEXT,
    is_active    BOOLEAN NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- IDENTITY LINKAGE
-- ============================================================

-- Links the identity provider's `sub` claim to a local user, so a verified
-- token resolves to exactly one role. Without this column the MCP layer would
-- have to trust role claims inside the token.
ALTER TABLE users ADD COLUMN oauth_subject VARCHAR(255) UNIQUE;
ALTER TABLE users ADD COLUMN oauth_issuer  VARCHAR(512);

CREATE INDEX idx_users_oauth_subject ON users(oauth_subject);

-- ============================================================
-- AUDIT: MCP CALL ATTRIBUTION
-- ============================================================

-- Machine-to-machine calls have a client identity but not always a user, so
-- user_id must be nullable for those rows to be recordable at all (INV-3).
ALTER TABLE audit_logs ALTER COLUMN user_id DROP NOT NULL;

ALTER TABLE audit_logs ADD COLUMN mcp_tool_name   VARCHAR(128);
ALTER TABLE audit_logs ADD COLUMN mcp_client_id   VARCHAR(255);
ALTER TABLE audit_logs ADD COLUMN mcp_request_id  VARCHAR(128);
ALTER TABLE audit_logs ADD COLUMN granted_scopes  TEXT[];
ALTER TABLE audit_logs ADD COLUMN allowed_tags    TEXT[];

-- Either a user or a client must be attributable; an anonymous audit row is
-- not an audit row.
ALTER TABLE audit_logs ADD CONSTRAINT audit_logs_attribution_check
    CHECK (user_id IS NOT NULL OR mcp_client_id IS NOT NULL);

CREATE INDEX idx_audit_mcp_tool ON audit_logs(mcp_tool_name);
CREATE INDEX idx_audit_mcp_client ON audit_logs(mcp_client_id);

-- ============================================================
-- RBAC RESOLUTION VIEWS
-- ============================================================

-- One query per MCP call resolves the caller's tag filter and scopes.
CREATE VIEW v_user_allowed_tags AS
SELECT
    u.user_id,
    u.oauth_subject,
    r.role_id,
    r.role_name,
    COALESCE(
        ARRAY_AGG(DISTINCT dt.tag_name) FILTER (WHERE dt.tag_name IS NOT NULL),
        '{}'
    ) AS allowed_tags
FROM users u
JOIN roles r ON r.role_id = u.role_id
LEFT JOIN role_permissions rp ON rp.role_id = r.role_id
LEFT JOIN document_tags dt ON dt.tag_id = rp.tag_id
WHERE u.is_active = TRUE
GROUP BY u.user_id, u.oauth_subject, r.role_id, r.role_name;

CREATE VIEW v_user_mcp_scopes AS
SELECT
    u.user_id,
    u.oauth_subject,
    COALESCE(
        ARRAY_AGG(DISTINCT rms.scope_name) FILTER (WHERE rms.scope_name IS NOT NULL),
        '{}'
    ) AS granted_scopes
FROM users u
LEFT JOIN role_mcp_scopes rms ON rms.role_id = u.role_id
WHERE u.is_active = TRUE
GROUP BY u.user_id, u.oauth_subject;
