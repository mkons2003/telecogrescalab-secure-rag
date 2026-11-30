"""Local-development bearer tokens that impersonate a section placeholder user.

Keycloak is the production verifier. Until that identity provider is running,
a developer can send `Authorization: Bearer role:<section>` and this module
maps it to the same `users.oauth_subject` the loader seeded (`role:junta`,
`role:catering`, …). Document grants still come from PostgreSQL; the token
only names who is calling.

The wrap is off unless `MCP_ALLOW_LOCAL_ROLE_TOKENS` is true. Anything that
does not match `role:<slug>` is forwarded to real introspection, so a JWT
cannot accidentally be treated as a role name.
"""

from __future__ import annotations

import re

from mcp.server.auth.provider import AccessToken, TokenVerifier

from mcp_server.rbac import scopes as scope_registry

ROLE_TOKEN_PREFIX = "role:"
_SAFE_ROLE = re.compile(r"^[0-9a-zàáèéíïòóúüçñ_-]{1,64}$")


def parse_local_role_token(token: str) -> str | None:
    """Return `role:<slug>` when `token` is a local-dev role bearer, else None."""
    raw = (token or "").strip()
    if not raw.lower().startswith(ROLE_TOKEN_PREFIX):
        return None
    name = raw[len(ROLE_TOKEN_PREFIX) :].strip().casefold()
    if not _SAFE_ROLE.match(name):
        return None
    return f"{ROLE_TOKEN_PREFIX}{name}"


class LocalRoleTokenVerifier(TokenVerifier):
    """Accept `role:<slug>` bearers, otherwise delegate to introspection."""

    def __init__(self, inner: TokenVerifier, *, resource_url: str) -> None:
        self._inner = inner
        self._resource_url = resource_url

    async def verify_token(self, token: str) -> AccessToken | None:
        subject = parse_local_role_token(token)
        if subject is not None:
            return AccessToken(
                token=token,
                client_id="local-role",
                scopes=list(scope_registry.ALL_SCOPES),
                resource=self._resource_url,
                subject=subject,
                claims={"sub": subject, "local_role": True},
            )
        return await self._inner.verify_token(token)
