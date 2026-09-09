"""Operational tools: ingestion visibility, no content exposure.

These front the PostgreSQL ingestion tables (`data_sources`,
`ingestion_jobs`). They return counters and timestamps only, never document
text, which is why they need no tag filter but do need an admin scope.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import Context, MCPServer

from mcp_server.guard import authorize_tool_call


def register(mcp: MCPServer) -> None:
    """Attach operational tools to the server."""

    @mcp.tool()
    async def list_data_sources(ctx: Context) -> dict[str, Any]:
        """List configured ingestion sources (Google Drive, Gmail/IMAP)."""
        await authorize_tool_call(ctx, "list_data_sources", require_tag_filter=False)

        raise NotImplementedError(
            "Data source listing is implemented in Phase 2."
        )

    @mcp.tool()
    async def get_ingestion_status(ctx: Context) -> dict[str, Any]:
        """Report the most recent ingestion jobs and their document counters."""
        await authorize_tool_call(
            ctx, "get_ingestion_status", require_tag_filter=False
        )

        raise NotImplementedError(
            "Ingestion job status is implemented in Phase 2."
        )
