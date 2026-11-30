"""Group messages into a thread and decide which history a reply may carry.

The thread key is the first `References` id, then `In-Reply-To`, then the
message's own id. Gmail's thread id is not used: it also groups by subject and
merges unrelated "Re: Reunió" conversations.

A reply chunk may include the parent text only when every tag of the reply was
already a tag of the parent. Otherwise a later recipient would read a message
they were never sent. Quoted text that is already inside the reply is always
kept: those recipients did receive it.
"""

from __future__ import annotations

from ingestion.mail.parse import ParsedMessage

_EXCERPT = 400


def assign_threads(messages: list[ParsedMessage]) -> list[ParsedMessage]:
    """Return the same messages with `thread_id` filled in."""
    threaded = []
    for message in messages:
        key = message.references[0] if message.references else message.in_reply_to
        threaded.append(_replace(message, thread_id=key or message.message_id))
    return threaded


def parent_excerpt(
    message: ParsedMessage,
    by_id: dict[str, ParsedMessage],
    reply_tags: tuple[str, ...],
    tags_of: dict[str, tuple[str, ...]],
) -> str:
    """Context line for a short reply, or empty when it would widen access."""
    if message.quoted.strip():
        return _clip(message.quoted)
    parent = _parent(message, by_id)
    if parent is None:
        return ""
    parent_tags = tags_of.get(parent.message_id)
    if not parent_tags or not set(reply_tags) <= set(parent_tags):
        return ""
    return _clip(parent.body)


def _parent(message: ParsedMessage, by_id: dict[str, ParsedMessage]) -> ParsedMessage | None:
    if message.in_reply_to and message.in_reply_to in by_id:
        return by_id[message.in_reply_to]
    for ref in reversed(message.references):
        if ref in by_id and ref != message.message_id:
            return by_id[ref]
    return None


def _clip(text: str) -> str:
    folded = " ".join(text.split())
    if len(folded) <= _EXCERPT:
        return folded
    return folded[: _EXCERPT - 1].rstrip() + "…"


def _replace(message: ParsedMessage, **changes) -> ParsedMessage:
    data = {name: getattr(message, name) for name in message.__slots__}
    data.update(changes)
    return ParsedMessage(**data)
