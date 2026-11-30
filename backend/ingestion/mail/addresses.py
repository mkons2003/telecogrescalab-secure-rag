"""Section address book: which mailbox or group maps to which RBAC tag.

The file is the vocabulary. An address that is not listed does not grant a tag,
even when it is on the association domain: a typo must not invent a section.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class AddressEntry:
    email: str
    tag: str
    kind: str


@dataclass(frozen=True, slots=True)
class AddressBook:
    domain: str
    entries: dict[str, AddressEntry]

    def tag_for(self, email: str) -> str | None:
        entry = self.entries.get(_normalize(email))
        return entry.tag if entry else None

    def on_domain(self, email: str) -> bool:
        normalized = _normalize(email)
        return bool(self.domain) and normalized.endswith("@" + self.domain)


def load_address_book(path: Path) -> AddressBook:
    """Read the JSON address book. Refuses a tag that is not a slug."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    domain = _normalize(str(payload.get("domain") or "")).lstrip("@")
    entries: dict[str, AddressEntry] = {}
    for raw, spec in (payload.get("addresses") or {}).items():
        email = _normalize(raw)
        if "@" not in email:
            raise ValueError(f"Address book entry {raw!r} is not an email.")
        tag = str(spec.get("tag") or "").strip().casefold()
        kind = str(spec.get("kind") or "mailbox").strip().casefold()
        if not tag or any(ch.isspace() for ch in tag):
            raise ValueError(f"Address {email} has no tag.")
        if kind not in {"mailbox", "group"}:
            raise ValueError(f"Address {email} has kind {kind!r}; use mailbox or group.")
        entries[email] = AddressEntry(email=email, tag=tag, kind=kind)
    if not entries:
        raise ValueError(f"Address book {path} has no addresses.")
    return AddressBook(domain=domain, entries=entries)


def _normalize(email: str) -> str:
    return (email or "").strip().casefold()
