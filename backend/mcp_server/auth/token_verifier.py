"""Token verification for the MCP resource server.

The MCP authorization spec (revision 2026-07-28) makes this server an OAuth 2.1
*resource server*: it never signs anyone in and never mints a token, it only
validates the bearer token on each request. Validation here covers signature
or introspection state, expiry, and — critically — audience binding, so a
token minted for another service cannot be replayed against this endpoint
(RFC 8707).
"""

from __future__ import annotations

import logging

import httpx2
from mcp.server.auth.provider import AccessToken, TokenVerifier

logger = logging.getLogger(__name__)


class IntrospectionTokenVerifier(TokenVerifier):
    """Validate tokens against the authorization server (RFC 7662).

    Introspection is chosen over local JWT validation because it reflects
    revocation immediately: disabling an account at the identity provider
    revokes the agent's access on the next call, which is the property the
    audit trail needs to stay truthful.
    """

    def __init__(
        self,
        *,
        introspection_endpoint: str,
        resource_url: str,
        client_id: str,
        client_secret: str,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._introspection_endpoint = introspection_endpoint
        self._resource_url = resource_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._timeout = httpx2.Timeout(timeout_seconds, connect=5.0)

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            async with httpx2.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    self._introspection_endpoint,
                    data={"token": token, "token_type_hint": "access_token"},
                    auth=(self._client_id, self._client_secret),
                    headers={"Accept": "application/json"},
                )
        except Exception:
            logger.warning("Token introspection request failed", exc_info=True)
            return None

        if response.status_code != 200:
            logger.warning(
                "Token introspection returned HTTP %s", response.status_code
            )
            return None

        claims = response.json()
        if not claims.get("active", False):
            return None

        audience = self._matching_audience(claims.get("aud"))
        if audience is None:
            logger.warning("Rejected token not bound to this resource server")
            return None

        return AccessToken(
            token=token,
            client_id=claims.get("client_id", ""),
            scopes=claims.get("scope", "").split(),
            expires_at=claims.get("exp"),
            resource=audience,
            subject=claims.get("sub"),
            claims=claims,
        )

    def _matching_audience(self, aud: str | list[str] | None) -> str | None:
        """Return the audience equal to this server's URI, else `None`.

        A token with no audience is rejected: unbound tokens are exactly what
        RFC 8707 exists to prevent.
        """
        if aud is None:
            return None
        candidates = aud if isinstance(aud, list) else [aud]
        for candidate in candidates:
            if candidate.rstrip("/") == self._resource_url.rstrip("/"):
                return candidate
        return None
