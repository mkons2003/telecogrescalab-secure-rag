"""Where a message comes from: an mbox file, a directory of .eml, or IMAP.

mbox (RFC 4155) is one file with many messages, separated by lines that start
with ``From ``. Google Takeout exports a mailbox in this format. Reading the
file needs no account and no network, which is what the stage corpus wants:
a snapshot of old mail, chosen by hand, from a file.

IMAP is the daily path for a mailbox this project controls (a new Gmail, not
the association's). The cursor is the last UID stored in
``data_sources.sync_cursor``. A failed run leaves the cursor where it was, so
the next run asks for the same tail again; Message-ID idempotency absorbs the
overlap.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

_FROM_SPLIT = re.compile(br"\n(?=From )")


def read_mbox(path: Path) -> list[bytes]:
    """Return each RFC 822 message in an mbox file, without the separator line."""
    raw = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if not raw.startswith(b"From "):
        raw = b"From importer@localhost\n" + raw
    messages = []
    for part in _FROM_SPLIT.split(b"\n" + raw):
        part = part.strip(b"\n")
        if not part.startswith(b"From "):
            continue
        _separator, _newline, body = part.partition(b"\n")
        if body.strip():
            messages.append(body)
    return messages


def read_eml_dir(path: Path) -> list[bytes]:
    """Every ``.eml`` file in a directory, non-recursive, by name."""
    return [item.read_bytes() for item in sorted(path.glob("*.eml"))]


def fetch_imap(
    *,
    host: str,
    port: int,
    user: str,
    password: str,
    mailbox: str = "INBOX",
    since_uid: int = 0,
) -> tuple[list[bytes], int]:
    """Download messages with UID greater than `since_uid`.

    Returns the raw messages and the highest UID seen. The caller stores that
    UID only after they have been ingested.
    """
    from imapclient import IMAPClient

    with IMAPClient(host, port=port, ssl=True) as client:
        client.login(user, password)
        client.select_folder(mailbox, readonly=True)
        uids = [uid for uid in client.search(["UID", f"{since_uid + 1}:*"]) if uid > since_uid]
        if not uids:
            return [], since_uid
        fetched = client.fetch(uids, ["RFC822"])
    messages = []
    highest = since_uid
    for uid in sorted(uids):
        payload = fetched.get(uid, {}).get(b"RFC822")
        if payload:
            messages.append(payload)
            highest = max(highest, int(uid))
    return messages, highest


def iter_sources(mbox: Path | None, eml_dir: Path | None) -> Iterator[bytes]:
    if mbox is not None:
        yield from read_mbox(mbox)
    if eml_dir is not None:
        yield from read_eml_dir(eml_dir)
