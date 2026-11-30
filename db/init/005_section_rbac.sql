-- ============================================================
-- DOMAIN: SECTION RBAC
-- Additive migration. Tables from 001–004 are extended, never replaced.
--
-- Association access is tag-based and fail-closed:
--   * junta sees every tag (roles.sees_all); the search still sends a
--     MatchAny filter of those names, never an unfiltered Qdrant query.
--   * every other section role sees its own tag plus `totgresca`.
--   * totgresca minutes are a tag of their own, even when they sit under
--     Junta/Actes/, so members never inherit the rest of junta.
-- ============================================================

ALTER TABLE roles ADD COLUMN IF NOT EXISTS sees_all BOOLEAN NOT NULL DEFAULT FALSE;

COMMENT ON COLUMN roles.sees_all IS
    'When true, allowed_tags is every name in document_tags. Search still '
    'pre-filters by that list (INV-1); it never runs an unfiltered query.';

-- The same classification stored on the document, copied onto each chunk so a
-- direct SQL read can be filtered without joining, and so a chunk cannot
-- silently outlive a document retag.
ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS tag_id INT REFERENCES document_tags(tag_id);

UPDATE document_chunks AS dc
   SET tag_id = d.tag_id
  FROM documents AS d
 WHERE dc.document_id = d.document_id
   AND dc.tag_id IS NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM document_chunks WHERE tag_id IS NULL
    ) THEN
        ALTER TABLE document_chunks ALTER COLUMN tag_id SET NOT NULL;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_chunks_tag ON document_chunks(tag_id);

-- A member can belong to several sections. users.role_id stays as the
-- display/primary role; grants are the union of user_roles (and, for rows
-- not yet backfilled, the primary role itself).
CREATE TABLE IF NOT EXISTS user_roles (
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    role_id INT NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, role_id)
);

INSERT INTO user_roles (user_id, role_id)
SELECT user_id, role_id FROM users
ON CONFLICT DO NOTHING;

ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS response_text TEXT;

COMMENT ON COLUMN audit_logs.response_text IS
    'Assistant answer when the MCP ask tool generated one. Search/read tools '
    'leave this NULL and record retrieved chunk ids instead.';

INSERT INTO document_tags (tag_name) VALUES
    ('totgresca')
ON CONFLICT (tag_name) DO NOTHING;

INSERT INTO roles (role_name, description, sees_all)
VALUES (
    'junta',
    'Board of the association: every document tag.',
    TRUE
)
ON CONFLICT (role_name) DO UPDATE SET sees_all = TRUE;

INSERT INTO users (email, password_hash, full_name, role_id, oauth_subject)
SELECT
    'junta@telecogresca.local',
    '!disabled',
    'Junta (placeholder user)',
    r.role_id,
    'role:junta'
FROM roles r
WHERE r.role_name = 'junta'
ON CONFLICT (email) DO UPDATE
    SET oauth_subject = EXCLUDED.oauth_subject,
        role_id = EXCLUDED.role_id,
        is_active = TRUE;

INSERT INTO user_roles (user_id, role_id)
SELECT u.user_id, u.role_id
FROM users u
WHERE u.oauth_subject = 'role:junta'
ON CONFLICT DO NOTHING;

INSERT INTO role_mcp_scopes (role_id, scope_name)
SELECT r.role_id, s.scope_name
FROM roles r
CROSS JOIN (VALUES
    ('rag:search'),
    ('rag:read_document'),
    ('rag:list_sources')
) AS s(scope_name)
WHERE r.role_name = 'junta'
ON CONFLICT DO NOTHING;

DROP VIEW IF EXISTS v_user_allowed_tags;
CREATE VIEW v_user_allowed_tags AS
WITH membership AS (
    SELECT u.user_id, u.oauth_subject, r.role_id, r.role_name, r.sees_all
      FROM users u
      JOIN user_roles ur ON ur.user_id = u.user_id
      JOIN roles r ON r.role_id = ur.role_id
     WHERE u.is_active = TRUE
    UNION
    SELECT u.user_id, u.oauth_subject, r.role_id, r.role_name, r.sees_all
      FROM users u
      JOIN roles r ON r.role_id = u.role_id
     WHERE u.is_active = TRUE
)
SELECT
    m.user_id,
    m.oauth_subject,
    MIN(m.role_id) AS role_id,
    CASE
        WHEN BOOL_OR(m.sees_all) THEN 'junta'
        ELSE STRING_AGG(DISTINCT m.role_name, '+' ORDER BY m.role_name)
    END AS role_name,
    CASE
        WHEN BOOL_OR(m.sees_all) THEN
            ARRAY(SELECT tag_name FROM document_tags ORDER BY tag_name)
        ELSE COALESCE(
            ARRAY_AGG(DISTINCT dt.tag_name) FILTER (WHERE dt.tag_name IS NOT NULL),
            '{}'
        )
    END AS allowed_tags,
    BOOL_OR(m.sees_all) AS sees_all
FROM membership m
LEFT JOIN role_permissions rp ON rp.role_id = m.role_id
LEFT JOIN document_tags dt ON dt.tag_id = rp.tag_id
GROUP BY m.user_id, m.oauth_subject;

DROP VIEW IF EXISTS v_user_mcp_scopes;
CREATE VIEW v_user_mcp_scopes AS
WITH membership AS (
    SELECT u.user_id, u.oauth_subject, ur.role_id
      FROM users u
      JOIN user_roles ur ON ur.user_id = u.user_id
     WHERE u.is_active = TRUE
    UNION
    SELECT u.user_id, u.oauth_subject, u.role_id
      FROM users u
     WHERE u.is_active = TRUE
)
SELECT
    m.user_id,
    m.oauth_subject,
    COALESCE(
        ARRAY_AGG(DISTINCT rms.scope_name) FILTER (WHERE rms.scope_name IS NOT NULL),
        '{}'
    ) AS granted_scopes
FROM membership m
LEFT JOIN role_mcp_scopes rms ON rms.role_id = m.role_id
GROUP BY m.user_id, m.oauth_subject;
