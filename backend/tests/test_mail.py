"""Mailbox preparation: tags, threads, signatures, mbox. No databases."""

from __future__ import annotations

from pathlib import Path

from ingestion.mail.addresses import load_address_book
from ingestion.mail.classify import classify
from ingestion.mail.clean import split_message
from ingestion.mail.prepare import prepare_mailbox
from ingestion.mail.sources import read_mbox

BOOK = load_address_book(
    Path(__file__).resolve().parents[2] / "config" / "mail_addresses.example.json"
)

MBOX = b"""From importer@localhost Mon Mar 11 10:00:00 2024
From: Marta Puig <rree@telecogresca.com>
To: marqueting@telecogresca.com
Cc: desconegut@telecogresca.com
Bcc: secret@telecogresca.com
Subject: Pressupost escenari
Message-ID: <m1@telecogresca.com>
Date: Tue, 12 Mar 2024 10:00:00 +0100
MIME-Version: 1.0
Content-Type: text/plain; charset=utf-8

Podem pujar l'escenari a 2.000 EUR?

-- 
Marta Puig
Cap de Finances
rree@telecogresca.com
+34 600 000 000

>From the committee, this line stays inside the message.

From importer@localhost Thu Mar 14 09:00:00 2024
From: Jordi <junta@telecogresca.com>
To: rree@telecogresca.com
Subject: Re: Pressupost escenari
Message-ID: <m2@telecogresca.com>
In-Reply-To: <m1@telecogresca.com>
References: <m1@telecogresca.com>
Date: Thu, 14 Mar 2024 09:00:00 +0100
MIME-Version: 1.0
Content-Type: text/plain; charset=utf-8

Si.

From importer@localhost Thu Mar 14 11:00:00 2024
From: Joan <marqueting@telecogresca.com>
To: propaganda@telecogresca.com
Subject: Re: cartell
Message-ID: <m3@telecogresca.com>
In-Reply-To: <absent@telecogresca.com>
References: <absent@telecogresca.com>
Date: Thu, 14 Mar 2024 11:00:00 +0100
MIME-Version: 1.0
Content-Type: text/plain; charset=utf-8

Si, ja esta.

El dia 1 de marc, Marta va escriure:
Pugeu el cartell?
"""


def test_section_to_section_is_visible_to_both_and_bcc_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "mail.mbox"
    path.write_bytes(MBOX)
    prepared = prepare_mailbox(read_mbox(path), BOOK)
    first = prepared.messages[0]

    assert first.tags.tags == ("finances", "marqueting")
    assert "secret@telecogresca.com" not in first.message.participants
    assert "desconegut@telecogresca.com" in prepared.unmapped
    assert "Cap de Finances" in first.text
    assert "+34" not in first.text
    assert "committee" in (first.message.body + first.message.quoted)
    assert len(prepared.messages) == 3
    assert first.message.thread_id == "m1@telecogresca.com"


def test_short_reply_keeps_the_question_only_when_the_audience_is_not_wider() -> None:
    prepared = prepare_mailbox(read_mbox_bytes(), BOOK)
    reply = next(item for item in prepared.messages if item.message.message_id.startswith("m2"))
    # junta + finances is wider than finances + marqueting, so the parent stays out.
    assert reply.context == ""
    assert "2.000" not in reply.text


def test_quoted_question_is_kept_because_the_recipients_already_saw_it() -> None:
    prepared = prepare_mailbox(read_mbox_bytes(), BOOK)
    reply = next(item for item in prepared.messages if item.message.message_id.startswith("m3"))
    assert "Pugeu el cartell" in reply.context
    assert reply.tags.tags == ("marqueting", "propaganda")
    assert reply.message.thread_id == "absent@telecogresca.com"


def test_unknown_sender_with_no_section_is_restricted() -> None:
    tags = classify(("persona@gmail.com",), BOOK)
    assert tags.tags == ("restricted",)
    assert tags.grants_access is False


def test_signature_keeps_role_and_drops_the_phone() -> None:
    body, _quoted, signature = split_message(
        "D'acord.\n\n-- \nMarta Puig\nCap de Finances\nrree@telecogresca.com\n600111222\n"
    )
    assert body == "D'acord."
    assert signature is not None
    assert signature.role == "Cap de Finances"
    assert signature.email == "rree@telecogresca.com"
    assert "600" not in (signature.name + signature.role + signature.email)


def read_mbox_bytes():
    from pathlib import Path as P
    import tempfile

    directory = P(tempfile.mkdtemp())
    path = directory / "mail.mbox"
    path.write_bytes(MBOX)
    return read_mbox(path)
