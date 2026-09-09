"""Resolve a verified access token into a database-backed `Principal`.

The token says *who is calling* and *what capabilities they were granted*.
PostgreSQL remains the authority on *which documents they may read*: the
`oauth_subject` on `users` links the identity provider's subject claim to a
role, and the role's `role_permissions` rows yield the tag filter. Token
claims are never trusted for document access.
"""

from __future__ import annotations

from mcp.server.auth.provider import AccessToken

from mcp_server.rbac.policy import AuthorizationError, Principal


async def resolve_principal(token: AccessToken, pool: object | None) -> Principal:
    """Build the `Principal` for one MCP request.

    `pool` is the PostgreSQL connection pool created in the server lifespan.
    When it is absent (local development without a database), the caller is
    reduced to a principal with no tags, which the pre-filter guard denies.
    """
    subject = token.subject or token.client_id
    if not subject:
        raise AuthorizationError("Token carries neither a subject nor a client id.")

    base = Principal(
        subject=subject,
        client_id=token.client_id,
        scopes=frozenset(token.scopes),
    )
    if pool is None:
        return base

    record = await _lookup_user_grants(pool, subject)
    if record is None:
        raise AuthorizationError(
            f"Token subject {subject!r} is not linked to an active user account."
        )

    user_id, role_name, allowed_tags = record
    return Principal(
        subject=subject,
        client_id=token.client_id,
        scopes=base.scopes,
        user_id=user_id,
        role_name=role_name,
        allowed_tags=tuple(allowed_tags),
    )


async def _lookup_user_grants(
    pool: object, subject: str
) -> tuple[int, str, list[str]] | None:
    """Read `(user_id, role_name, allowed_tags)` for an OAuth subject.

    Backed by the `v_user_allowed_tags` view from
    `db/init/003_mcp_rbac_schema.sql`. Implemented in Phase 2 alongside the
    PostgreSQL client in `backend/db/`.
    """
    raise NotImplementedError(
        "PostgreSQL RBAC lookup is implemented in Phase 2 (backend/db/postgres.py)."
    )
