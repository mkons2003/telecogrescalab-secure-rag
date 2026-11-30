"""Per-call authorization for MCP tools and resources.

Enforcement order for every tool call:

1. Authentication — a verified `AccessToken` must exist (INV-5, fail closed).
2. Scope check — the token carries the tool's required scopes, else deny.
3. Tag resolution — the caller's `allowed_tags` are read from PostgreSQL RBAC.
4. Pre-filter guard — an empty tag set can never reach Qdrant (INV-1).

Steps 2-4 are deliberately separate: a valid token is not an authorization
decision, and a scope is not a document grant.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError

from mcp_server.rbac import scopes as scope_registry


class AuthorizationError(ToolError):
    """Caller is authenticated but not allowed to perform this call.

    Subclasses `ToolError` so the message reaches the model as a readable tool
    error instead of leaking a traceback or a protocol-level failure.
    """


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated caller, as resolved for one MCP request."""

    subject: str
    client_id: str
    scopes: frozenset[str]
    user_id: int | None = None
    role_name: str | None = None
    allowed_tags: tuple[str, ...] = field(default=())
    sees_all: bool = False
    tester_email: str | None = None

    def has_scopes(self, required: tuple[str, ...]) -> bool:
        return self.scopes.issuperset(required)


def current_access_token(*, allow_unauthenticated: bool) -> AccessToken:
    """Return the verified token for this request, or fail closed.

    `get_access_token()` returns `None` outside an authenticated HTTP request,
    which includes stdio and the in-memory test client. Those transports have
    no `Authorization` header, so treating "no token" as "no restrictions"
    would silently disable RBAC. Only an explicit local-development flag may
    relax this, and never in a deployed configuration.
    """
    token = get_access_token()
    if token is not None:
        return token
    if allow_unauthenticated:
        from mcp_server.config import mcp_settings

        subject = mcp_settings().dev_subject.strip() or "local-dev"
        return AccessToken(
            token="local-dev",
            client_id="local-dev",
            scopes=list(scope_registry.ALL_SCOPES),
            subject=subject,
        )
    raise AuthorizationError(
        "Unauthenticated MCP call rejected: this server requires an OAuth 2.1 "
        "bearer token over Streamable HTTP."
    )


def require_scopes(principal: Principal, tool_name: str) -> None:
    """Reject a call whose token lacks the tool's scopes (HTTP 403 semantics)."""
    required = scope_registry.required_scopes(tool_name)
    if not principal.has_scopes(required):
        missing = sorted(set(required) - principal.scopes)
        raise AuthorizationError(
            f"Tool {tool_name!r} requires scope(s) {', '.join(missing)}, "
            "which this token does not carry."
        )


def assert_pre_filter(principal: Principal, tool_name: str) -> tuple[str, ...]:
    """Return the RBAC tag filter, refusing to search without one.

    INV-1: a Qdrant search with no tag filter would traverse every vector in
    the collection. An empty `allowed_tags` means "this role may read nothing",
    which must deny the call rather than widen it.
    """
    if not principal.allowed_tags:
        raise AuthorizationError(
            f"Tool {tool_name!r} denied: role {principal.role_name or 'unknown'!r} "
            "has no document tags granted, so no search filter can be built."
        )
    return principal.allowed_tags
