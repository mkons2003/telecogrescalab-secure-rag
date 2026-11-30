"""MCP-specific configuration, read from the environment."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ENV = Path(__file__).resolve().parents[2] / ".env"


class MCPSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_REPO_ENV if _REPO_ENV.is_file() else ".env",
        env_file_encoding="utf-8",
        env_prefix="MCP_",
        extra="ignore",
    )

    server_name: str = "telecogresca-secure-rag"
    transport: str = "streamable-http"
    host: str = "0.0.0.0"
    port: int = 8080

    # Canonical public URL of this endpoint. Tokens must be bound to it
    # (RFC 8707), and the RFC 9728 discovery document is published under it.
    resource_server_url: str = "http://127.0.0.1:8080/mcp"
    oauth_issuer_url: str = "http://127.0.0.1:8081/realms/telecogresca"
    oauth_introspection_endpoint: str = (
        "http://127.0.0.1:8081/realms/telecogresca/protocol/openid-connect/token/introspect"
    )
    oauth_client_id: str = ""
    oauth_client_secret: str = ""

    # Escape hatch for local stdio experiments only. Must stay False for any
    # deployed configuration: it bypasses token verification entirely.
    allow_unauthenticated_stdio: bool = False
    # When the stdio escape hatch is on, resolve this oauth_subject against
    # PostgreSQL (e.g. role:propaganda). Empty still fail-closes (no tags).
    dev_subject: str = ""
    # Local HTTP experiments without Keycloak. Accepts Bearer `role:<section>`
    # mapped to `users.oauth_subject`. Document grants still come from Postgres.
    # Must stay False in any deployed configuration.
    allow_local_role_tokens: bool = False
    # Stage web. Accepts short-lived tokens signed with STAGE_TOKEN_SECRET.
    # The browser never sees them; only the stage app mints one per question.
    allow_stage_tokens: bool = False


@lru_cache(maxsize=1)
def mcp_settings() -> MCPSettings:
    return MCPSettings()
