-- Section roles/tags folded like Google groups: lowercase, no accents, no separators.
-- Drive folder "IDENTITAT I GÈNERE" → tag/role identitatigenere.

-- Rename the accented financing section to the folded form.
UPDATE document_tags SET tag_name = 'financament' WHERE tag_name = 'finançament';
UPDATE roles SET role_name = 'financament' WHERE role_name = 'finançament';
UPDATE users
   SET email = 'financament@telecogresca.local',
       oauth_subject = 'role:financament',
       full_name = 'financament (placeholder user)'
 WHERE oauth_subject = 'role:finançament'
    OR email = 'finançament@telecogresca.local';

INSERT INTO document_tags (tag_name) VALUES
    ('bar'),
    ('catering'),
    ('ctu'),
    ('engrescat'),
    ('escenari'),
    ('festadedia'),
    ('financament'),
    ('identitatigenere'),
    ('instalacio'),
    ('it'),
    ('junta'),
    ('marqueting'),
    ('multimedia'),
    ('musica'),
    ('propaganda'),
    ('seguretat'),
    ('totgresca'),
    ('restricted')
ON CONFLICT (tag_name) DO NOTHING;

-- Prefer short web slugs when an earlier seed used long folded forms.
-- If both old and new exist, move FKs to the short name then drop the old row.

DO $$
DECLARE
    old_tag INT;
    new_tag INT;
    old_role INT;
    new_role INT;
BEGIN
    -- instal·lació: installacio → instalacio
    SELECT tag_id INTO old_tag FROM document_tags WHERE tag_name = 'installacio';
    SELECT tag_id INTO new_tag FROM document_tags WHERE tag_name = 'instalacio';
    IF old_tag IS NOT NULL AND new_tag IS NOT NULL AND old_tag <> new_tag THEN
        UPDATE documents SET tag_id = new_tag WHERE tag_id = old_tag;
        UPDATE document_chunks SET tag_id = new_tag WHERE tag_id = old_tag;
        INSERT INTO document_tag_links (document_id, tag_id)
        SELECT document_id, new_tag FROM document_tag_links WHERE tag_id = old_tag
        ON CONFLICT DO NOTHING;
        DELETE FROM document_tag_links WHERE tag_id = old_tag;
        INSERT INTO role_permissions (role_id, tag_id)
        SELECT role_id, new_tag FROM role_permissions WHERE tag_id = old_tag
        ON CONFLICT DO NOTHING;
        DELETE FROM role_permissions WHERE tag_id = old_tag;
        DELETE FROM document_tags WHERE tag_id = old_tag;
    ELSIF old_tag IS NOT NULL AND new_tag IS NULL THEN
        UPDATE document_tags SET tag_name = 'instalacio' WHERE tag_id = old_tag;
    END IF;

    SELECT role_id INTO old_role FROM roles WHERE role_name = 'installacio';
    SELECT role_id INTO new_role FROM roles WHERE role_name = 'instalacio';
    IF old_role IS NOT NULL AND new_role IS NOT NULL AND old_role <> new_role THEN
        UPDATE users SET role_id = new_role WHERE role_id = old_role;
        INSERT INTO user_roles (user_id, role_id)
        SELECT user_id, new_role FROM user_roles WHERE role_id = old_role
        ON CONFLICT DO NOTHING;
        DELETE FROM user_roles WHERE role_id = old_role;
        INSERT INTO role_permissions (role_id, tag_id)
        SELECT new_role, tag_id FROM role_permissions WHERE role_id = old_role
        ON CONFLICT DO NOTHING;
        DELETE FROM role_permissions WHERE role_id = old_role;
        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'role_mcp_scopes') THEN
            INSERT INTO role_mcp_scopes (role_id, scope_name)
            SELECT new_role, scope_name FROM role_mcp_scopes WHERE role_id = old_role
            ON CONFLICT DO NOTHING;
            DELETE FROM role_mcp_scopes WHERE role_id = old_role;
        END IF;
        DELETE FROM roles WHERE role_id = old_role;
    ELSIF old_role IS NOT NULL AND new_role IS NULL THEN
        UPDATE roles SET role_name = 'instalacio' WHERE role_id = old_role;
    END IF;

    UPDATE users
       SET email = 'instalacio@telecogresca.local',
           oauth_subject = 'role:instalacio',
           full_name = 'instalacio (placeholder user)'
     WHERE (oauth_subject = 'role:installacio'
            OR email = 'installacio@telecogresca.local')
       AND NOT EXISTS (
           SELECT 1 FROM users
            WHERE oauth_subject = 'role:instalacio'
               OR email = 'instalacio@telecogresca.local'
       );

    -- seguretat i logística: seguretatilogistica → seguretat
    SELECT tag_id INTO old_tag FROM document_tags WHERE tag_name = 'seguretatilogistica';
    SELECT tag_id INTO new_tag FROM document_tags WHERE tag_name = 'seguretat';
    IF old_tag IS NOT NULL AND new_tag IS NOT NULL AND old_tag <> new_tag THEN
        UPDATE documents SET tag_id = new_tag WHERE tag_id = old_tag;
        UPDATE document_chunks SET tag_id = new_tag WHERE tag_id = old_tag;
        INSERT INTO document_tag_links (document_id, tag_id)
        SELECT document_id, new_tag FROM document_tag_links WHERE tag_id = old_tag
        ON CONFLICT DO NOTHING;
        DELETE FROM document_tag_links WHERE tag_id = old_tag;
        INSERT INTO role_permissions (role_id, tag_id)
        SELECT role_id, new_tag FROM role_permissions WHERE tag_id = old_tag
        ON CONFLICT DO NOTHING;
        DELETE FROM role_permissions WHERE tag_id = old_tag;
        DELETE FROM document_tags WHERE tag_id = old_tag;
    ELSIF old_tag IS NOT NULL AND new_tag IS NULL THEN
        UPDATE document_tags SET tag_name = 'seguretat' WHERE tag_id = old_tag;
    END IF;

    SELECT role_id INTO old_role FROM roles WHERE role_name = 'seguretatilogistica';
    SELECT role_id INTO new_role FROM roles WHERE role_name = 'seguretat';
    IF old_role IS NOT NULL AND new_role IS NOT NULL AND old_role <> new_role THEN
        UPDATE users SET role_id = new_role WHERE role_id = old_role;
        INSERT INTO user_roles (user_id, role_id)
        SELECT user_id, new_role FROM user_roles WHERE role_id = old_role
        ON CONFLICT DO NOTHING;
        DELETE FROM user_roles WHERE role_id = old_role;
        INSERT INTO role_permissions (role_id, tag_id)
        SELECT new_role, tag_id FROM role_permissions WHERE role_id = old_role
        ON CONFLICT DO NOTHING;
        DELETE FROM role_permissions WHERE role_id = old_role;
        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'role_mcp_scopes') THEN
            INSERT INTO role_mcp_scopes (role_id, scope_name)
            SELECT new_role, scope_name FROM role_mcp_scopes WHERE role_id = old_role
            ON CONFLICT DO NOTHING;
            DELETE FROM role_mcp_scopes WHERE role_id = old_role;
        END IF;
        DELETE FROM roles WHERE role_id = old_role;
    ELSIF old_role IS NOT NULL AND new_role IS NULL THEN
        UPDATE roles SET role_name = 'seguretat' WHERE role_id = old_role;
    END IF;

    UPDATE users
       SET email = 'seguretat@telecogresca.local',
           oauth_subject = 'role:seguretat',
           full_name = 'seguretat (placeholder user)'
     WHERE (oauth_subject = 'role:seguretatilogistica'
            OR email = 'seguretatilogistica@telecogresca.local')
       AND NOT EXISTS (
           SELECT 1 FROM users
            WHERE oauth_subject = 'role:seguretat'
               OR email = 'seguretat@telecogresca.local'
       );
END $$;
