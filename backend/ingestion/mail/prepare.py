"""Pure preparation of a mailbox: parse, dedupe, classify, thread, render.

Nothing here touches PostgreSQL, Qdrant or MinIO. The loader consumes the
`PreparedMessage` list, and `--dry-run` prints it.
"""

from __future__ import annotations

from dataclasses import dataclass

from ingestion.mail.addresses import AddressBook
from ingestion.mail.classify import MailTags, classify
from ingestion.mail.parse import ParsedMessage, merge_copies, parse_message
from ingestion.mail.render import render_message
from ingestion.mail.threads import assign_threads, parent_excerpt


@dataclass(frozen=True, slots=True)
class PreparedMessage:
    message: ParsedMessage
    tags: MailTags
    text: str
    context: str


@dataclass(frozen=True, slots=True)
class PreparedMailbox:
    messages: tuple[PreparedMessage, ...]
    unmapped: tuple[str, ...]


def prepare_mailbox(raw_messages: list[bytes], book: AddressBook) -> PreparedMailbox:
    parsed = merge_copies([parse_message(raw) for raw in raw_messages])
    parsed = assign_threads(parsed)
    by_id = {message.message_id: message for message in parsed}
    # Tags first, so a reply can decide whether the parent text is safe to embed.
    tagged = [(message, classify(message.participants, book)) for message in parsed]
    tags_of = {message.message_id: mail_tags.tags for message, mail_tags in tagged}
    prepared: list[PreparedMessage] = []
    unmapped: list[str] = []
    for message, mail_tags in tagged:
        for email in mail_tags.unmapped:
            if email not in unmapped:
                unmapped.append(email)
        context = parent_excerpt(message, by_id, mail_tags.tags, tags_of)
        role = message.signature.role if message.signature else ""
        prepared.append(
            PreparedMessage(
                message=message,
                tags=mail_tags,
                context=context,
                text=render_message(message, tags=mail_tags.tags, context=context, role=role),
            )
        )
    return PreparedMailbox(messages=tuple(prepared), unmapped=tuple(unmapped))
