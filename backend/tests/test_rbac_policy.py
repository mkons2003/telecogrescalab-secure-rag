"""Authorization tests for the MCP boundary.

These cover the decisions that must never regress: a token without the tool's
scope is refused, and a role with no granted tags cannot reach Qdrant.
"""

from __future__ import annotations

import pytest

from mcp_server.rbac import scopes
from mcp_server.rbac.policy import (
    AuthorizationError,
    Principal,
    assert_pre_filter,
    require_scopes,
)


def principal(*, granted: tuple[str, ...], tags: tuple[str, ...] = ()) -> Principal:
    return Principal(
        subject="user-1",
        client_id="claude-desktop",
        scopes=frozenset(granted),
        user_id=1,
        role_name="bar_volunteer",
        allowed_tags=tags,
    )


def test_scope_grants_matching_tool() -> None:
    require_scopes(principal(granted=(scopes.RAG_SEARCH,)), "search_knowledge_base")


def test_missing_scope_is_refused() -> None:
    with pytest.raises(AuthorizationError):
        require_scopes(principal(granted=(scopes.RAG_SEARCH,)), "get_document_chunk")


def test_unknown_tool_has_no_implicit_policy() -> None:
    with pytest.raises(KeyError):
        require_scopes(principal(granted=scopes.ALL_SCOPES), "delete_everything")


def test_role_without_tags_cannot_search() -> None:
    with pytest.raises(AuthorizationError):
        assert_pre_filter(
            principal(granted=(scopes.RAG_SEARCH,), tags=()), "search_knowledge_base"
        )


def test_granted_tags_become_the_filter() -> None:
    caller = principal(granted=(scopes.RAG_SEARCH,), tags=("bar_ops", "general"))
    assert assert_pre_filter(caller, "search_knowledge_base") == ("bar_ops", "general")


def test_ask_tool_requires_read_scope() -> None:
    with pytest.raises(AuthorizationError):
        require_scopes(principal(granted=(scopes.RAG_SEARCH,)), "ask_knowledge_base")


def test_ask_tool_grants_when_both_scopes_present() -> None:
    require_scopes(
        principal(granted=(scopes.RAG_SEARCH, scopes.RAG_READ_DOCUMENT)),
        "ask_knowledge_base",
    )
