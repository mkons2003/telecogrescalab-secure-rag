"""Retrieval tools: the RBAC-filtered view of Qdrant and PostgreSQL.

These are the only tools an LLM host uses to read association content. Each one
authorizes first and passes the resolved `allowed_tags` down as a mandatory
argument, so the retrieval code cannot be called without a filter.

Retrieval bodies land in Phase 2/4; the authorization path around them is
complete and is what the tests exercise.
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer
from pydantic import Field

from mcp_server.guard import authorize_tool_call


def register(mcp: MCPServer) -> None:
    """Attach retrieval tools to the server."""

    @mcp.tool()
    async def search_knowledge_base(
        query: Annotated[str, Field(description="Natural-language question.")],
        ctx: Context,
        top_k: Annotated[int, Field(ge=1, le=20)] = 5,
    ) -> dict[str, Any]:
        """Search meeting minutes and emails the caller is allowed to read."""
        call = await authorize_tool_call(ctx, "search_knowledge_base")
        allowed_tags = call.principal.allowed_tags

        raise NotImplementedError(
            "Qdrant pre-filtered search is implemented in Phase 2. "
            f"Authorized filter for this call: {list(allowed_tags)}."
        )

    @mcp.tool()
    async def get_document_chunk(
        chunk_id: Annotated[str, Field(description="UUID of the chunk to read.")],
        ctx: Context,
    ) -> dict[str, Any]:
        """Read one chunk's text, if its document tag is granted to the caller."""
        call = await authorize_tool_call(ctx, "get_document_chunk")

        raise NotImplementedError(
            "Chunk read-through is implemented in Phase 2; it must re-check the "
            "document tag against allowed_tags rather than trusting chunk_id."
        )

    @mcp.tool()
    async def get_document_metadata(
        document_id: Annotated[str, Field(description="UUID of the document.")],
        ctx: Context,
    ) -> dict[str, Any]:
        """Return registry metadata (filename, source URI, ingestion date)."""
        call = await authorize_tool_call(ctx, "get_document_metadata")

        raise NotImplementedError(
            "Document registry lookup is implemented in Phase 2."
        )

    @mcp.tool()
    async def list_accessible_tags(ctx: Context) -> dict[str, Any]:
        """Report which document tags the caller's role may read."""
        call = await authorize_tool_call(
            ctx, "list_accessible_tags", require_tag_filter=False
        )
        return {
            "role": call.principal.role_name,
            "allowed_tags": list(call.principal.allowed_tags),
            "scopes": sorted(call.principal.scopes),
        }
