"""Which sections may read one message.

A message is readable by every section that sent it or received it in To or Cc.
Bcc is ignored: it is only present on the sender's copy and is not reliable.
An address on the association domain that is not in the book grants nothing and
is reported, so it can be mapped. Anything that matches no section is
`restricted` (junta, via sees_all).
"""

from __future__ import annotations

from dataclasses import dataclass

from ingestion.mail.addresses import AddressBook

RESTRICTED = "restricted"
# These tags do not name a section folder. A message that only has them still
# has a classification; they are just not the "primary" section.
_SHARED = frozenset({RESTRICTED, "totgresca"})


@dataclass(frozen=True, slots=True)
class MailTags:
    tags: tuple[str, ...]
    primary: str
    unmapped: tuple[str, ...]

    @property
    def grants_access(self) -> bool:
        """True when the message may widen a document it attaches.

        `restricted` means "we could not place it". That must not spread onto
        a Drive file. A real section, totgresca or junta may.
        """
        return any(tag != RESTRICTED for tag in self.tags)


def classify(addresses: tuple[str, ...], book: AddressBook) -> MailTags:
    """Union the tags of every listed address. Order is stable."""
    found: list[str] = []
    unmapped: list[str] = []
    for raw in addresses:
        email = (raw or "").strip().casefold()
        if "@" not in email:
            continue
        tag = book.tag_for(email)
        if tag:
            if tag not in found:
                found.append(tag)
            continue
        if book.on_domain(email) and email not in unmapped:
            unmapped.append(email)
    tags = tuple(sorted(found)) if found else (RESTRICTED,)
    return MailTags(tags=tags, primary=_primary(tags), unmapped=tuple(unmapped))


def _primary(tags: tuple[str, ...]) -> str:
    sections = sorted(tag for tag in tags if tag not in _SHARED)
    if sections:
        return sections[0]
    if "totgresca" in tags:
        return "totgresca"
    return RESTRICTED
