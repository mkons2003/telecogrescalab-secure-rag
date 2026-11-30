"""MCP server bootstrap.

This module builds the MCP resource server that fronts the hybrid RAG stack.
Run it over Streamable HTTP: authorization is an HTTP concern, so stdio has no
`Authorization` header and therefore no RBAC enforcement path.

    python -m mcp_server.server
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from pydantic import AnyHttpUrl

from config.settings import Settings, get_settings
from mcp_server.auth.local_roles import LocalRoleTokenVerifier
from mcp_server.auth.stage_tokens import StageTokenVerifier
from mcp_server.auth.token_verifier import IntrospectionTokenVerifier
from mcp_server.config import MCPSettings, mcp_settings
from mcp_server.rbac import scopes as scope_registry
from mcp_server.resources import catalog
from mcp_server.tools import operations, retrieval

logger = logging.getLogger(__name__)


@dataclass
class StackClients:
    """Connections shared by every request.

    The Streamable HTTP lifespan runs once at startup in SDK v2, so pools
    built here are created once per process rather than per session.
    """

    settings: Settings | None = None
    pg_pool: object | None = None
    qdrant: object | None = None
    minio: object | None = None
    rerank_score_fn: object | None = None


@asynccontextmanager
async def lifespan(_: MCPServer) -> AsyncIterator[StackClients]:
    """Open data-layer clients used by authorized retrieval."""
    from ingestion.loading import postgres_registry
    from ingestion.loading import qdrant_index as vectors

    app_settings = get_settings()
    clients = StackClients(settings=app_settings)
    try:
        try:
            clients.qdrant = vectors.build_client(app_settings)
        except Exception:
            logger.exception("Qdrant client could not be opened")
        try:
            conn = postgres_registry.connect(app_settings)
            try:
                postgres_registry.apply_section_rbac_schema(conn)
                conn.commit()
            finally:
                conn.close()
        except Exception:
            logger.exception("PostgreSQL is unreachable; MCP will fail closed")
        yield clients
    finally:
        close = getattr(clients.qdrant, "close", None)
        if callable(close):
            close()


def build_server(settings: MCPSettings | None = None) -> MCPServer:
    """Construct the MCP server with auth, tools, and resources registered."""
    settings = settings or mcp_settings()

    verifier: TokenVerifier = IntrospectionTokenVerifier(
        introspection_endpoint=settings.oauth_introspection_endpoint,
        resource_url=settings.resource_server_url,
        client_id=settings.oauth_client_id,
        client_secret=settings.oauth_client_secret,
    )
    if settings.allow_stage_tokens:
        import os

        secret = os.environ.get("STAGE_TOKEN_SECRET", "").strip()
        if not secret:
            raise RuntimeError(
                "MCP_ALLOW_STAGE_TOKENS is set but STAGE_TOKEN_SECRET is empty."
            )
        logger.warning(
            "Stage tokens are enabled. Only bearers signed by the stage web are "
            "accepted on this path."
        )
        verifier = StageTokenVerifier(
            verifier, secret=secret, resource_url=settings.resource_server_url
        )
    if settings.allow_local_role_tokens:
        logger.warning(
            "MCP_ALLOW_LOCAL_ROLE_TOKENS is enabled: Bearer role:<section> is "
            "accepted without Keycloak. Never use this outside local development."
        )
        verifier = LocalRoleTokenVerifier(
            verifier, resource_url=settings.resource_server_url
        )

    mcp = MCPServer(
        settings.server_name,
        instructions=(
            "Retrieval over Telecogresca meeting minutes and mailing lists. "
            "Every search is filtered to the calling user's authorized "
            "document tags; results outside that grant do not exist for this "
            "caller."
        ),
        token_verifier=verifier,
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(settings.oauth_issuer_url),
            resource_server_url=AnyHttpUrl(settings.resource_server_url),
            required_scopes=list(scope_registry.BASELINE_SCOPES),
            validate_token_resource=True,
        ),
        lifespan=lifespan,
    )

    retrieval.register(mcp)
    operations.register(mcp)
    catalog.register(mcp)
    return mcp


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = mcp_settings()

    if settings.allow_unauthenticated_stdio:
        logger.warning(
            "MCP_ALLOW_UNAUTHENTICATED_STDIO is enabled: RBAC enforcement is "
            "bypassed. Never use this outside local development."
        )
    if settings.allow_local_role_tokens:
        logger.warning(
            "Local role bearers are enabled (MCP_ALLOW_LOCAL_ROLE_TOKENS). "
            "Send Authorization: Bearer role:<section>."
        )

    server = build_server(settings)
    server.run(
        transport="streamable-http",
        host=settings.host,
        port=settings.port,
    )


if __name__ == "__main__":
    main()
