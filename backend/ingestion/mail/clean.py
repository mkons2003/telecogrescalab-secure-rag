"""Split a message body into the new text, the quoted history, and the signature.

The quoted history is not discarded. A reply that only says "sí" is meaningless
without the question it answers, and that question is usually the quoted part.
The signature leaves the body (it would repeat on every message) but its name,
email and role are returned so they can be stored. Phone numbers are not.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_WROTE = re.compile(
    r"^(on .+ wrote:|el .+ va escriure:|el .+ escribi[oó]:|le .+ a écrit\s*:)\s*$",
    re.IGNORECASE,
)
_SIG_MARK = re.compile(
    r"^(--\s*$|--\s+|salutacions\b|atentament\b|una abraçada\b|saludos\b|"
    r"best regards\b|cordialment\b|records\b)",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"[\w.+\-]+@[\w.\-]+\.\w+")
_PHONE = re.compile(r"^\+?[\d][\d\s().-]{6,}$")
_ROLE = re.compile(
    r"\b(cap de|coordinaci[oó]|tresorer|secretari[a]?|president|presidenta|"
    r"vocal|kapo)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Signature:
    name: str
    email: str
    role: str


def split_message(text: str) -> tuple[str, str, Signature | None]:
    """Return `(new text, quoted context, signature)`."""
    new, quoted = _split_quote(text or "")
    body, signature = _split_signature(new)
    return body.strip(), quoted.strip(), signature


def _split_quote(text: str) -> tuple[str, str]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for index, line in enumerate(lines):
        stripped = line.strip()
        if _WROTE.match(stripped) or stripped.startswith(">"):
            new = "\n".join(lines[:index])
            quote = _unwrap("\n".join(lines[index + (0 if stripped.startswith(">") else 1) :]))
            return new, quote
    return text, ""


def _unwrap(text: str) -> str:
    cleaned = []
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith(">"):
            stripped = stripped.lstrip(">").strip()
        if _WROTE.match(stripped):
            continue
        cleaned.append(stripped)
    return "\n".join(line for line in cleaned if line)


def _split_signature(text: str) -> tuple[str, Signature | None]:
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if not _SIG_MARK.match(line.strip()):
            continue
        signature = _parse_signature("\n".join(lines[index:]))
        if signature is None:
            continue
        return "\n".join(lines[:index]), signature
    return text, None


def _parse_signature(block: str) -> Signature | None:
    name = ""
    email = ""
    role = ""
    for raw in block.split("\n"):
        line = raw.strip()
        if not line or line == "--" or line.startswith("-- "):
            continue
        compact = line.replace(" ", "")
        if _PHONE.match(line) or _PHONE.match(compact):
            continue
        found = _EMAIL.search(line)
        if found and not email:
            email = found.group(0).casefold()
            continue
        if _ROLE.search(line) and not role:
            role = line
            continue
        if not name:
            name = line
    if not (name or email or role):
        return None
    return Signature(name=name, email=email, role=role)
