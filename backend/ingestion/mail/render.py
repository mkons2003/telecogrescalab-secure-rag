"""The text that is chunked and embedded for one message.

The prefix carries what a citation needs and what a one-word reply does not:
who wrote, the role taken from the signature, when, and which files were
attached. The body no longer contains the signature or the quoted history;
the quoted history is one explicit "En resposta a" line.
"""

from __future__ import annotations

from ingestion.mail.clean import Signature
from ingestion.mail.parse import ParsedMessage


def render_message(
    message: ParsedMessage,
    *,
    tags: tuple[str, ...],
    context: str,
    role: str = "",
) -> str:
    who = message.sender_name or message.sender_email or "(desconegut)"
    if role:
        who = f"{who} ({role})"
    when = message.sent_at.strftime("%Y-%m-%d") if message.sent_at else "data desconeguda"
    lines = [
        f"De: {who} <{message.sender_email}> · {', '.join(tags)} · {when}",
        f"Assumpte: {message.subject or '(sense assumpte)'}",
    ]
    if message.to or message.cc:
        lines.append("Per a: " + ", ".join((*message.to, *message.cc)))
    names = [item.filename for item in message.attachments]
    if names:
        lines.append("Adjunts: " + ", ".join(names))
    if context:
        lines.append(f"En resposta a: «{context}»")
    lines.append("")
    lines.append(message.body or "(sense text)")
    return "\n".join(lines)


def signature_role(message: ParsedMessage) -> Signature | None:
    """Signature fields worth storing. A phone number never arrives here."""
    return message.signature
