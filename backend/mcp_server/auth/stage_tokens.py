"""Short-lived tokens the stage web mints for one question.

The browser never holds a `role:` bearer. The web signs `who` (the Google
account) and `which role they picked`, and this verifier checks the signature,
the expiry and the audience. Document grants still come from PostgreSQL via
the `role:<section>` subject.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from mcp.server.auth.provider import AccessToken, TokenVerifier

from mcp_server.rbac import scopes as scope_registry

PREFIX = "stg."
TOKEN_TTL_SECONDS = 120
# A tester may search and read. Operational scopes stay off this surface.
STAGE_SCOPES = (scope_registry.RAG_SEARCH, scope_registry.RAG_READ_DOCUMENT)


def sign_stage_token(
    *,
    secret: str,
    role: str,
    tester_email: str,
    audience: str,
    now: int | None = None,
) -> str:
    """Return a bearer the stage MCP accepts for the next two minutes."""
    if not secret:
        raise ValueError("STAGE_TOKEN_SECRET is empty.")
    issued = int(time.time() if now is None else now)
    payload = {
        "sub": f"role:{role.strip().casefold()}",
        "tester": tester_email.strip().casefold(),
        "aud": audience.rstrip("/"),
        "exp": issued + TOKEN_TTL_SECONDS,
    }
    body = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = _b64(_mac(secret, body))
    return f"{PREFIX}{body}.{signature}"


def read_stage_token(token: str, *, secret: str, audience: str, now: int | None = None) -> dict | None:
    """Return the payload when the signature, expiry and audience all match."""
    if not secret or not token.startswith(PREFIX):
        return None
    rest = token[len(PREFIX) :]
    body, dot, signature = rest.partition(".")
    if not body or not dot or not signature:
        return None
    expected = _mac(secret, body)
    try:
        given = _unb64(signature)
    except ValueError:
        return None
    if not hmac.compare_digest(expected, given):
        return None
    try:
        payload = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if str(payload.get("aud") or "").rstrip("/") != audience.rstrip("/"):
        return None
    exp = payload.get("exp")
    current = int(time.time() if now is None else now)
    if not isinstance(exp, int) or exp < current:
        return None
    subject = str(payload.get("sub") or "")
    tester = str(payload.get("tester") or "")
    if not subject.startswith("role:") or "@" not in tester:
        return None
    return payload


class StageTokenVerifier(TokenVerifier):
    """Accept `stg.` bearers, otherwise delegate."""

    def __init__(self, inner: TokenVerifier, *, secret: str, resource_url: str) -> None:
        self._inner = inner
        self._secret = secret
        self._resource_url = resource_url

    async def verify_token(self, token: str) -> AccessToken | None:
        payload = read_stage_token(token, secret=self._secret, audience=self._resource_url)
        if payload is None:
            if token.startswith(PREFIX):
                return None
            return await self._inner.verify_token(token)
        return AccessToken(
            token=token,
            client_id="stage-web",
            scopes=list(STAGE_SCOPES),
            resource=self._resource_url,
            subject=str(payload["sub"]),
            expires_at=int(payload["exp"]),
            claims={"sub": payload["sub"], "tester": payload["tester"], "stage": True},
        )


def _mac(secret: str, body: str) -> bytes:
    return hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)
