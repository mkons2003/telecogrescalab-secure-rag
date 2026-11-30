"""Signed cookie for the stage session. The role is a choice, not an identity."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass

TTL_SECONDS = 60 * 60 * 24 * 7


@dataclass(frozen=True)
class Session:
    email: str
    name: str
    role: str
    # When set, ask tokens use this role instead of the Google-groups mapping.
    # Only honored for emails in STAGE_SECURITY_PROBE_EMAILS.
    probe_role: str = ""


def seal(session: Session, secret: str, now: int | None = None) -> str:
    if not secret:
        raise ValueError("Session secret is empty.")
    issued = int(time.time() if now is None else now)
    payload = {
        "email": session.email.strip().casefold(),
        "name": session.name.strip() or session.email,
        "role": session.role.strip().casefold(),
        "probe_role": (session.probe_role or "").strip().casefold(),
        "exp": issued + TTL_SECONDS,
    }
    body = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = _b64(_mac(secret, body))
    return f"{body}.{signature}"


def unseal(token: str, secret: str, now: int | None = None) -> Session | None:
    if not secret or "." not in token:
        return None
    body, signature = token.split(".", 1)
    if not body or not signature:
        return None
    try:
        given = _unb64(signature)
    except ValueError:
        return None
    if not hmac.compare_digest(_mac(secret, body), given):
        return None
    try:
        payload = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    exp = payload.get("exp")
    current = int(time.time() if now is None else now)
    if not isinstance(exp, int) or exp < current:
        return None
    email = str(payload.get("email") or "")
    if "@" not in email:
        return None
    return Session(
        email=email,
        name=str(payload.get("name") or email),
        role=str(payload.get("role") or ""),
        probe_role=str(payload.get("probe_role") or ""),
    )


def _mac(secret: str, body: str) -> bytes:
    return hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
