"""Audit trail for MCP tool calls (GDPR Art. 30).

INV-3 requires that every call reaching data access produces a record, and
denials are as interesting as successes: a rejected call is the evidence that
RBAC held. Records are written to `audit_logs` in PostgreSQL, which is the
append-only side of the stack.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from mcp_server.rbac.policy import Principal


@dataclass(frozen=True, slots=True)
class ToolCallAudit:
    """One row destined for `audit_logs`."""

    action: str
    mcp_tool_name: str
    mcp_request_id: str
    mcp_client_id: str
    granted_scopes: tuple[str, ...]
    allowed_tags: tuple[str, ...]
    user_id: int | None
    response_status: str
    query_text: str | None = None
    chunks_returned: tuple[str, ...] = ()
    pii_entities_masked: dict[str, int] | None = None
    # default_factory, not a plain default: a bare `datetime.now(UTC)` here is
    # evaluated once at import, which would stamp every audit record in the
    # process with the same time and make the trail useless as evidence.
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


def build_record(
    principal: Principal,
    *,
    tool_name: str,
    request_id: str,
    response_status: str,
    query_text: str | None = None,
    chunks_returned: tuple[str, ...] = (),
) -> ToolCallAudit:
    return ToolCallAudit(
        action="mcp_tool_call",
        mcp_tool_name=tool_name,
        mcp_request_id=request_id,
        mcp_client_id=principal.client_id,
        granted_scopes=tuple(sorted(principal.scopes)),
        allowed_tags=principal.allowed_tags,
        user_id=principal.user_id,
        response_status=response_status,
        query_text=query_text,
        chunks_returned=chunks_returned,
    )


async def write(record: ToolCallAudit, pool: object | None) -> None:
    """Persist an audit record.

    Implemented in Phase 2 with the PostgreSQL client. Until then this raises
    rather than silently dropping records, so no tool can ship believing it is
    audited when it is not.
    """
    raise NotImplementedError(
        "Audit persistence is implemented in Phase 2 (backend/db/postgres.py)."
    )
