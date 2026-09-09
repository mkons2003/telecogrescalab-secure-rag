"""Single entry point every MCP tool uses to authorize itself.

Keeping the sequence in one function means a new tool cannot accidentally skip
a step, and the audit record is written from the same place the decision is
made.
"""

from __future__ import annotations

from dataclasses import dataclass

from mcp.server.mcpserver import Context

from mcp_server.auth.principal import resolve_principal
from mcp_server.rbac import policy
from mcp_server.rbac.policy import Principal


@dataclass(frozen=True, slots=True)
class AuthorizedCall:
    """Outcome of a successful authorization check."""

    principal: Principal
    tool_name: str
    request_id: str


async def authorize_tool_call(
    ctx: Context,
    tool_name: str,
    *,
    require_tag_filter: bool = True,
) -> AuthorizedCall:
    """Authenticate, check scopes, resolve tags, and guard the pre-filter.

    `require_tag_filter=False` is only for tools that expose no document
    content (for example, reporting which tags a caller may read).
    """
    from mcp_server.config import mcp_settings

    settings = mcp_settings()
    token = policy.current_access_token(
        allow_unauthenticated=settings.allow_unauthenticated_stdio
    )

    principal = await resolve_principal(token, _pool_from(ctx))
    policy.require_scopes(principal, tool_name)
    if require_tag_filter:
        policy.assert_pre_filter(principal, tool_name)

    return AuthorizedCall(
        principal=principal,
        tool_name=tool_name,
        request_id=str(ctx.request_id),
    )


def _pool_from(ctx: Context) -> object | None:
    """Fetch the PostgreSQL pool placed in the server lifespan state."""
    lifespan_state = getattr(ctx.request_context, "lifespan_context", None)
    return getattr(lifespan_state, "pg_pool", None)
