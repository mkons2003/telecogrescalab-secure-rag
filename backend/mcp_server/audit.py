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
    response_text: str | None = None
    chunks_returned: tuple[str, ...] = ()
    conversation_id: str | None = None
    conversation_turn: int | None = None
    tester_email: str | None = None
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
    response_text: str | None = None,
    chunks_returned: tuple[str, ...] = (),
    conversation_id: str | None = None,
    conversation_turn: int | None = None,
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
        response_text=response_text,
        chunks_returned=chunks_returned,
        conversation_id=conversation_id,
        conversation_turn=conversation_turn,
        tester_email=principal.tester_email,
    )


async def write(record: ToolCallAudit, pool: object | None) -> int:
    """Persist an audit record. Refuses to drop it on the floor."""
    if pool is None:
        raise RuntimeError(
            "Cannot write an audit row: PostgreSQL is not configured. "
            "A tool that reached data access must not run unaudited."
        )

    import asyncio

    from ingestion.loading import postgres_registry

    def _persist() -> int:
        owns_connection = False
        conn = pool
        if not hasattr(pool, "cursor"):
            conn = postgres_registry.connect(pool)
            owns_connection = True
        try:
            log_id = postgres_registry.insert_audit(
                conn,
                user_id=record.user_id,
                action=record.action,
                response_status=record.response_status,
                query_text=record.query_text,
                response_text=record.response_text,
                chunks_returned=record.chunks_returned,
                mcp_tool_name=record.mcp_tool_name,
                mcp_client_id=record.mcp_client_id,
                mcp_request_id=record.mcp_request_id,
                granted_scopes=record.granted_scopes,
                allowed_tags=record.allowed_tags,
                conversation_id=record.conversation_id,
                conversation_turn=record.conversation_turn,
                tester_email=record.tester_email,
            )
            conn.commit()
            return log_id
        finally:
            if owns_connection:
                conn.close()

    return await asyncio.to_thread(_persist)
