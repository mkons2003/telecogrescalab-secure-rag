"""Create the section tags, roles, and placeholder users a load discovers.

Tags are still not invented from a typo in `--tag` or `INGEST_TAG_RULES`.
They *are* created from first-level folders under the corpus, because those
folders *are* the vocabulary the association uses. Each new tag is granted to
the matching section role plus `totgresca`; junta does not need a per-tag
grant because `sees_all` expands to every name in `document_tags` at query
time.

Placeholder users exist so MCP can be exercised before the real membership
feed exists. Subject claim: `role:<tag>`. A person in two sections later is
one user with two `user_roles` rows; the view unions the tags.
"""

from __future__ import annotations

import logging
import re

from ingestion.loading.classify import JUNTA_ROLE, RESTRICTIVE_DEFAULT, TOTGRESCA_TAG

logger = logging.getLogger(__name__)

_SAFE_NAME = re.compile(r"^[0-9a-zàáèéíïòóúüçñ_-]{1,64}$")

MEMBER_SCOPES = ("rag:search", "rag:read_document")
JUNTA_SCOPES = ("rag:search", "rag:read_document", "rag:list_sources")


def ensure_section_rbac(conn, tags: set[str]) -> None:
    """Insert missing tags/roles/users and the fail-closed grants."""
    wanted = {_clean(tag) for tag in tags}
    wanted.discard("")
    wanted.add(TOTGRESCA_TAG)
    wanted.add(RESTRICTIVE_DEFAULT)

    with conn.cursor() as cur:
        for tag in sorted(wanted):
            cur.execute(
                "INSERT INTO document_tags (tag_name) VALUES (%s) "
                "ON CONFLICT (tag_name) DO NOTHING",
                (tag,),
            )

        _ensure_junta(cur)

        for tag in sorted(wanted):
            if tag in {RESTRICTIVE_DEFAULT, TOTGRESCA_TAG, JUNTA_ROLE}:
                continue
            _ensure_section(cur, tag)

    logger.info(
        "Section RBAC ready: tags=%s",
        ", ".join(sorted(wanted)),
    )


def _ensure_junta(cur) -> None:
    cur.execute(
        """
        INSERT INTO roles (role_name, description, sees_all)
        VALUES (%s, %s, TRUE)
        ON CONFLICT (role_name) DO UPDATE SET sees_all = TRUE
        RETURNING role_id
        """,
        (JUNTA_ROLE, "Board of the association: every document tag."),
    )
    junta_id = int(cur.fetchone()[0])
    cur.execute(
        """
        INSERT INTO users (email, password_hash, full_name, role_id, oauth_subject)
        VALUES (%s, '!disabled', %s, %s, %s)
        ON CONFLICT (email) DO UPDATE
            SET oauth_subject = EXCLUDED.oauth_subject,
                role_id = EXCLUDED.role_id,
                is_active = TRUE
        RETURNING user_id
        """,
        (
            "junta@telecogresca.local",
            "Junta (placeholder user)",
            junta_id,
            f"role:{JUNTA_ROLE}",
        ),
    )
    user_id = int(cur.fetchone()[0])
    cur.execute(
        "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s) "
        "ON CONFLICT DO NOTHING",
        (user_id, junta_id),
    )
    for scope in JUNTA_SCOPES:
        cur.execute(
            "INSERT INTO role_mcp_scopes (role_id, scope_name) VALUES (%s, %s) "
            "ON CONFLICT DO NOTHING",
            (junta_id, scope),
        )


def _ensure_section(cur, tag: str) -> None:
    cur.execute(
        """
        INSERT INTO roles (role_name, description, sees_all)
        VALUES (%s, %s, FALSE)
        ON CONFLICT (role_name) DO UPDATE SET description = EXCLUDED.description
        RETURNING role_id
        """,
        (tag, f"Members of section {tag}."),
    )
    role_id = int(cur.fetchone()[0])
    cur.execute(
        """
        INSERT INTO users (email, password_hash, full_name, role_id, oauth_subject)
        VALUES (%s, '!disabled', %s, %s, %s)
        ON CONFLICT (email) DO UPDATE
            SET oauth_subject = EXCLUDED.oauth_subject,
                role_id = EXCLUDED.role_id,
                is_active = TRUE
        RETURNING user_id
        """,
        (
            f"{tag}@telecogresca.local",
            f"{tag} (placeholder user)",
            role_id,
            f"role:{tag}",
        ),
    )
    user_id = int(cur.fetchone()[0])
    cur.execute(
        "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s) "
        "ON CONFLICT DO NOTHING",
        (user_id, role_id),
    )
    for grant in (tag, TOTGRESCA_TAG):
        cur.execute(
            """
            INSERT INTO role_permissions (role_id, tag_id)
            SELECT %s, tag_id FROM document_tags WHERE tag_name = %s
            ON CONFLICT DO NOTHING
            """,
            (role_id, grant),
        )
    for scope in MEMBER_SCOPES:
        cur.execute(
            "INSERT INTO role_mcp_scopes (role_id, scope_name) VALUES (%s, %s) "
            "ON CONFLICT DO NOTHING",
            (role_id, scope),
        )


def _clean(tag: str) -> str:
    name = (tag or "").strip().casefold()
    if not _SAFE_NAME.match(name):
        raise ValueError(
            f"Refusing to create tag {tag!r}: names must be lowercase slugs "
            "matching a Drive section folder."
        )
    return name
