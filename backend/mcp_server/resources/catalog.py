"""Resources describing what the caller may read, not the content itself.

Resources are attachable context in most hosts, so anything published here can
end up in a prompt without a tool call. Two consequences shape this module:

- Document *text* is never a resource. It stays behind `get_document_chunk`,
  where the tag check and the audit record happen per call.
- MinIO blobs are not exposed at all. Raw PDFs and EMLs carry unmasked PII and
  the association's original attachments; if a re-processing path ever needs
  them, it belongs behind an admin tool issuing a short-lived presigned URL,
  not behind a resource URI.
"""

from __future__ import annotations

import json

from mcp.server.mcpserver import Context, MCPServer

from mcp_server.guard import authorize_tool_call
from mcp_server.rbac import scopes as scope_registry


def register(mcp: MCPServer) -> None:
    """Attach catalog resources to the server."""

    @mcp.resource(
        "telecogresca://policy/rbac-model",
        name="RBAC model",
        mime_type="application/json",
    )
    def rbac_model() -> str:
        """Describe the scopes this server publishes and what each one gates."""
        return json.dumps(
            {
                "scopes": list(scope_registry.ALL_SCOPES),
                "baseline_scopes": list(scope_registry.BASELINE_SCOPES),
                "tool_scopes": {
                    tool: list(required)
                    for tool, required in scope_registry.TOOL_SCOPES.items()
                },
                "notes": (
                    "Scopes gate tool access. Document access is decided per "
                    "call from PostgreSQL role_permissions, never from token "
                    "claims."
                ),
            },
            indent=2,
        )

    @mcp.resource(
        "telecogresca://catalog/accessible-tags/{who}",
        name="Accessible document tags",
        mime_type="application/json",
    )
    async def accessible_tags(who: str, ctx: Context) -> str:
        """List the document tags granted to the calling identity.

        SDK v2 only injects `Context` on templated resource URIs. `{who}` is
        a template slot (use `me`); grants always come from the bearer token,
        never from the path.
        """
        del who
        call = await authorize_tool_call(
            ctx, "list_accessible_tags", require_tag_filter=False
        )
        return json.dumps(
            {
                "role": call.principal.role_name,
                "allowed_tags": list(call.principal.allowed_tags),
            },
            indent=2,
        )
