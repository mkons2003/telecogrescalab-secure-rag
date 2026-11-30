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
        tester_email=_tester(token),
    )
    if pool is None:
        return base

    record = await _lookup_user_grants(pool, subject)
    if record is None:
        raise AuthorizationError(
            f"Token subject {subject!r} is not linked to an active user account."
        )

    user_id, role_name, allowed_tags, sees_all = record
    return Principal(
        subject=subject,
        client_id=token.client_id,
        scopes=base.scopes,
        user_id=user_id,
        role_name=role_name,
        allowed_tags=tuple(allowed_tags),
        sees_all=sees_all,
        tester_email=base.tester_email,
    )


def _tester(token: AccessToken) -> str | None:
    claims = getattr(token, "claims", None) or {}
    if not isinstance(claims, dict):
        return None
    email = str(claims.get("tester") or "").strip().casefold()
    return email or None


async def _lookup_user_grants(
    pool: object, subject: str
) -> tuple[int, str, list[str], bool] | None:
    """Read grants for an OAuth subject from `v_user_allowed_tags`."""
    import asyncio

    from ingestion.loading import postgres_registry

    def _read() -> tuple[int, str, list[str], bool] | None:
        owns_connection = False
        conn = pool
        if not hasattr(pool, "cursor"):
            conn = postgres_registry.connect(pool)
            owns_connection = True
        try:
            found = postgres_registry.lookup_user_grants(conn, subject)
        finally:
            if owns_connection:
                conn.close()
        if found is None:
            return None
        user_id, role_name, tags, sees_all = found
        return user_id, role_name, list(tags), sees_all

    return await asyncio.to_thread(_read)
