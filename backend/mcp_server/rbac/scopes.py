"""OAuth scopes published by this MCP resource server.

Scopes are coarse capability grants carried by the access token. They gate
*which tool* may be called. They never decide *which documents* the caller may
read: that is the `allowed_tags` decision resolved from PostgreSQL per call
(see `rbac.policy`). Both checks must pass.
"""

from __future__ import annotations

from typing import Final

RAG_SEARCH: Final = "rag:search"
RAG_READ_DOCUMENT: Final = "rag:read_document"
RAG_LIST_SOURCES: Final = "rag:list_sources"
RAG_ADMIN: Final = "rag:admin"

# Advertised in the RFC 9728 Protected Resource Metadata document.
ALL_SCOPES: Final[tuple[str, ...]] = (
    RAG_SEARCH,
    RAG_READ_DOCUMENT,
    RAG_LIST_SOURCES,
    RAG_ADMIN,
)

# Every token must carry this; per-tool scopes are checked on top of it.
BASELINE_SCOPES: Final[tuple[str, ...]] = (RAG_SEARCH,)

# Tool name -> scopes the caller must hold to invoke it.
TOOL_SCOPES: Final[dict[str, tuple[str, ...]]] = {
    "search_knowledge_base": (RAG_SEARCH,),
    "ask_knowledge_base": (RAG_SEARCH, RAG_READ_DOCUMENT),
    "get_document_metadata": (RAG_READ_DOCUMENT,),
    "get_document_chunk": (RAG_READ_DOCUMENT,),
    "get_document_text": (RAG_READ_DOCUMENT,),
    "list_accessible_tags": (RAG_SEARCH,),
    "list_data_sources": (RAG_LIST_SOURCES,),
    "get_ingestion_status": (RAG_LIST_SOURCES, RAG_ADMIN),
}


def required_scopes(tool_name: str) -> tuple[str, ...]:
    """Scopes for a tool. Unknown tools are denied rather than allowed."""
    try:
        return TOOL_SCOPES[tool_name]
    except KeyError as exc:
        raise KeyError(f"No scope policy registered for tool {tool_name!r}") from exc
