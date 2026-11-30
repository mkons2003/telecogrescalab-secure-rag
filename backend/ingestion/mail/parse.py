"""Turn one RFC 822 message into headers, body and attachments.

Bcc is not read. The same Message-ID in several mailboxes is one message; the
caller unions the recipients before classifying.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime

from ingestion.mail.clean import Signature, split_message


@dataclass(frozen=True, slots=True)
class Attachment:
    filename: str
    content_type: str
    content: bytes

    @property
    def size(self) -> int:
        return len(self.content)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


@dataclass(frozen=True, slots=True)
class ParsedMessage:
    message_id: str
    subject: str
    sender_name: str
    sender_email: str
    to: tuple[str, ...]
    cc: tuple[str, ...]
    sent_at: datetime | None
    body: str
    quoted: str
    signature: Signature | None
    attachments: tuple[Attachment, ...]
    in_reply_to: str
    references: tuple[str, ...]
    raw_sha256: str
    raw: bytes = b""
    thread_id: str = ""
    labels: tuple[str, ...] = ()

    @property
    def participants(self) -> tuple[str, ...]:
        """Sender plus To and Cc. Bcc is not a participant."""
        seen: list[str] = []
        for email in (self.sender_email, *self.to, *self.cc):
            normalized = email.strip().casefold()
            if normalized and normalized not in seen:
                seen.append(normalized)
        return tuple(seen)


def parse_message(raw: bytes) -> ParsedMessage:
    """Parse one message. A missing Message-ID falls back to the bytes hash."""
    message = BytesParser(policy=policy.default).parsebytes(raw)
    sender_name, sender_email = _first(message.get("from"))
    body_text, html = _bodies(message)
    text = body_text or _html_to_text(html)
    body, quoted, signature = split_message(text)
    message_id = _msgid(message.get("message-id")) or "sha256:" + hashlib.sha256(raw).hexdigest()
    return ParsedMessage(
        message_id=message_id,
        subject=str(message.get("subject") or "").strip(),
        sender_name=sender_name,
        sender_email=sender_email,
        to=_emails(message.get("to")),
        cc=_emails(message.get("cc")),
        sent_at=_date(message.get("date")),
        body=body,
        quoted=quoted,
        signature=signature,
        attachments=tuple(_attachments(message)),
        in_reply_to=_msgid(message.get("in-reply-to")),
        references=tuple(
            _msgid(part) for part in str(message.get("references") or "").split() if _msgid(part)
        ),
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        raw=raw,
        labels=tuple(
            part.strip()
            for part in str(message.get("x-gmail-labels") or "").split(",")
            if part.strip()
        ),
    )


def merge_copies(messages: list[ParsedMessage]) -> list[ParsedMessage]:
    """One row per Message-ID. Recipients are the union of every copy."""
    merged: dict[str, ParsedMessage] = {}
    for message in messages:
        current = merged.get(message.message_id)
        if current is None:
            merged[message.message_id] = message
            continue
        merged[message.message_id] = ParsedMessage(
            message_id=current.message_id,
            subject=current.subject or message.subject,
            sender_name=current.sender_name or message.sender_name,
            sender_email=current.sender_email or message.sender_email,
            to=tuple(dict.fromkeys((*current.to, *message.to))),
            cc=tuple(dict.fromkeys((*current.cc, *message.cc))),
            sent_at=current.sent_at or message.sent_at,
            body=current.body or message.body,
            quoted=current.quoted or message.quoted,
            signature=current.signature or message.signature,
            attachments=current.attachments or message.attachments,
            in_reply_to=current.in_reply_to or message.in_reply_to,
            references=current.references or message.references,
            raw_sha256=current.raw_sha256,
            raw=current.raw,
            thread_id=current.thread_id,
            labels=tuple(dict.fromkeys((*current.labels, *message.labels))),
        )
    return list(merged.values())


def _emails(header: object) -> tuple[str, ...]:
    found: list[str] = []
    for _name, email in getaddresses([str(header or "")]):
        normalized = email.strip().casefold()
        if normalized and normalized not in found:
            found.append(normalized)
    return tuple(found)


def _first(header: object) -> tuple[str, str]:
    pairs = getaddresses([str(header or "")])
    if not pairs:
        return "", ""
    name, email = pairs[0]
    return name.strip(), email.strip().casefold()


def _msgid(value: object) -> str:
    text = str(value or "").strip().strip("<>").strip()
    return text.casefold()


def _date(value: object) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(str(value))
    except (TypeError, ValueError, IndexError):
        return None
    if parsed.tzinfo is None:
        from datetime import UTC

        return parsed.replace(tzinfo=UTC)
    return parsed


def _bodies(message) -> tuple[str, str]:
    plain = ""
    html = ""
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_disposition() == "attachment":
                continue
            kind = part.get_content_type()
            if kind == "text/plain" and not plain:
                plain = part.get_content()
            elif kind == "text/html" and not html:
                html = part.get_content()
    else:
        kind = message.get_content_type()
        content = message.get_content()
        if kind == "text/html":
            html = content
        else:
            plain = content
    return str(plain or ""), str(html or "")


def _html_to_text(html: str) -> str:
    if not html:
        return ""
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "lxml").get_text("\n")


def _attachments(message) -> list[Attachment]:
    if not message.is_multipart():
        return []
    found: list[Attachment] = []
    for part in message.walk():
        filename = part.get_filename()
        disposition = part.get_content_disposition()
        if not filename and disposition != "attachment":
            continue
        if part.get_content_maintype() == "multipart":
            continue
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        found.append(
            Attachment(
                filename=filename or "adjunt",
                content_type=part.get_content_type(),
                content=payload,
            )
        )
    return found
