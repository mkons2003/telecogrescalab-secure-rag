"""Local-dev MCP role bearers: parse strictly, never swallow a real token."""

from __future__ import annotations

import asyncio

import pytest
from mcp.server.auth.provider import AccessToken, TokenVerifier

from mcp_server.auth.local_roles import LocalRoleTokenVerifier, parse_local_role_token
from mcp_server.rbac import scopes


@pytest.mark.parametrize(
    ("token", "subject"),
    [
        ("role:junta", "role:junta"),
        ("role:catering", "role:catering"),
        ("  ROLE:Catering  ", "role:catering"),
        ("role:bar_ops", "role:bar_ops"),
    ],
)
def test_parse_accepts_section_slugs(token: str, subject: str) -> None:
    assert parse_local_role_token(token) == subject


@pytest.mark.parametrize(
    "token",
    [
        "",
        "junta",
        "Bearer role:junta",
        "role:",
        "role: ",
        "role:Junta/../catering",
        "role:catering extra",
        "eyJhbGciOiJIUzI1NiJ9.payload.sig",
    ],
)
def test_parse_rejects_anything_else(token: str) -> None:
    assert parse_local_role_token(token) is None


class _RecordingVerifier(TokenVerifier):
    def __init__(self) -> None:
        self.seen: list[str] = []

    async def verify_token(self, token: str) -> AccessToken | None:
        self.seen.append(token)
        return None


def test_wrapper_mints_a_subject_for_role_bearers() -> None:
    inner = _RecordingVerifier()
    verifier = LocalRoleTokenVerifier(inner, resource_url="http://127.0.0.1:8080/mcp")

    async def _run() -> None:
        token = await verifier.verify_token("role:catering")
        assert token is not None
        assert token.subject == "role:catering"
        assert token.resource == "http://127.0.0.1:8080/mcp"
        assert scopes.RAG_SEARCH in token.scopes
        assert scopes.RAG_READ_DOCUMENT in token.scopes
        assert inner.seen == []

    asyncio.run(_run())


def test_wrapper_forwards_jwts_to_introspection() -> None:
    inner = _RecordingVerifier()
    verifier = LocalRoleTokenVerifier(inner, resource_url="http://127.0.0.1:8080/mcp")
    jwt = "eyJhbGciOiJIUzI1NiJ9.payload.sig"

    async def _run() -> None:
        assert await verifier.verify_token(jwt) is None
        assert inner.seen == [jwt]

    asyncio.run(_run())
