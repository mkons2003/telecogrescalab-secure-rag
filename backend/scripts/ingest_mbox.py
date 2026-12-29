"""Ingest mail into the same stack as Drive, without reading Telecogresca live.

Stage uses a snapshot, not the association's mailboxes:

    python backend/scripts/ingest_mbox.py --mbox data/mail/antic.mbox --dry-run
    python backend/scripts/ingest_mbox.py --mbox data/mail/antic.mbox
    python backend/scripts/ingest_mbox.py --eml-dir data/mail/incoming

Daily mail for an account this project controls (a new Gmail, with an app
password) is the IMAP path. The cursor is the last UID; a failed run does not
advance it.

    python backend/scripts/ingest_mbox.py --imap

Copy config/mail_addresses.example.json to config/mail_addresses.json and map
each section address before the first real load. An address on the association
domain that is missing from the file grants no tag and is printed at the end.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

from config.settings import get_settings  # noqa: E402
from ingestion.embedding import (  # noqa: E402
    MODEL_DIMENSIONS,
    build_embedder,
)
from ingestion.loading import minio_store, postgres_registry  # noqa: E402
from ingestion.loading import qdrant_index as vectors  # noqa: E402
from ingestion.loading.rbac_seed import ensure_section_rbac  # noqa: E402
from ingestion.mail.addresses import load_address_book  # noqa: E402
from ingestion.mail.load import MailLoadContext, load_message  # noqa: E402
from ingestion.mail.prepare import prepare_mailbox  # noqa: E402
from ingestion.mail.sources import fetch_imap, read_eml_dir, read_mbox  # noqa: E402

logger = logging.getLogger("ingest_mbox")

EXAMPLE_BOOK = REPO_ROOT / "config" / "mail_addresses.example.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--mbox", type=Path, help="Takeout/mbox snapshot to ingest.")
    parser.add_argument("--eml-dir", type=Path, help="Directory of .eml files.")
    parser.add_argument(
        "--imap",
        action="store_true",
        help="Fetch new messages from IMAP_USER (the stage account, not Telecogresca).",
    )
    parser.add_argument("--address-book", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--embedding-model",
        default="",
        help="Defaults to EMBEDDING_MODEL. Use deterministic-sha256 for an offline run.",
    )
    return parser.parse_args()


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args()
    if not args.mbox and not args.eml_dir and not args.imap:
        print("Cal --mbox, --eml-dir o --imap.", file=sys.stderr)
        return 2

    book_path = _book_path(args.address_book)
    book = load_address_book(book_path)
    settings = get_settings()

    raw, imap_cursor = _read_sources(args, settings)
    if not raw:
        print("Cap missatge nou.")
        if imap_cursor is not None and not args.dry_run:
            _advance_cursor(settings, imap_cursor)
        return 0

    prepared = prepare_mailbox(raw, book)
    if args.dry_run:
        _print_dry_run(prepared, book_path)
        return 0

    model = args.embedding_model or settings.embedding_model
    failed = _load(prepared, book, settings, model, args.force)
    if imap_cursor is not None and failed == 0:
        _advance_cursor(settings, imap_cursor)
    _print_unmapped(prepared.unmapped)
    return 1 if failed else 0


def _book_path(explicit: Path | None) -> Path:
    if explicit:
        return explicit
    settings = get_settings()
    configured = Path(settings.mail_address_book)
    if not configured.is_absolute():
        configured = REPO_ROOT / configured
    if configured.is_file():
        return configured
    if EXAMPLE_BOOK.is_file():
        print(
            f"No hi ha {configured}. Es fa servir l'exemple {EXAMPLE_BOOK}. "
            "Copia'l i completa les adreces abans d'una càrrega real."
        )
        return EXAMPLE_BOOK
    raise SystemExit("No s'ha trobat el fitxer d'adreces.")


def _read_sources(args, settings) -> tuple[list[bytes], int | None]:
    raw: list[bytes] = []
    if args.mbox:
        raw.extend(read_mbox(args.mbox))
    if args.eml_dir:
        raw.extend(read_eml_dir(args.eml_dir))
    cursor = None
    if args.imap:
        if not settings.imap_host or not settings.imap_user:
            raise SystemExit("IMAP_HOST i IMAP_USER són necessaris per a --imap.")
        since = _current_cursor(settings)
        messages, highest = fetch_imap(
            host=settings.imap_host,
            port=settings.imap_port,
            user=settings.imap_user,
            password=settings.imap_password,
            mailbox=settings.imap_mailbox,
            since_uid=since,
        )
        raw.extend(messages)
        cursor = highest
    return raw, cursor


def _load(prepared, book, settings, model: str, force: bool) -> int:
    embedder = build_embedder(
        model,
        api_key=settings.openai_api_key,
        dimensions=settings.embedding_dimensions or MODEL_DIMENSIONS.get(model),
        batch_size=settings.embedding_batch_size,
    )
    store = minio_store.RawObjectStore.from_settings(settings)
    store.ensure_bucket()
    client = vectors.build_client(settings)
    vectors.ensure_collection(client, settings.qdrant_collection, embedder.dimensions)

    failed = 0
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        conn.commit()
        tags = {tag for item in prepared.messages for tag in item.tags.tags}
        tags.update(entry.tag for entry in book.entries.values())
        ensure_section_rbac(conn, tags)
        conn.commit()
        postgres_registry.assert_tags_exist(conn, tags)

        source_id = postgres_registry.ensure_source(
            conn,
            source_type="mbox",
            source_name="Mail snapshot",
            config={"address_book": settings.mail_address_book},
        )
        job_id = postgres_registry.start_job(
            conn, source_id=source_id, trigger_type="manual_load"
        )
        conn.commit()
        ctx = MailLoadContext(
            store=store,
            vector_client=client,
            collection=settings.qdrant_collection,
            embedder=embedder,
            source_id=source_id,
            job_id=job_id,
            force=force,
            max_tokens=settings.chunk_max_tokens,
            overlap_tokens=settings.chunk_overlap_tokens,
            upsert_batch_size=settings.qdrant_upsert_batch_size,
            max_attachment_bytes=settings.mail_max_attachment_bytes,
        )
        loaded = skipped = 0
        for item in prepared.messages:
            try:
                status = load_message(conn, item, ctx)
            except Exception as exc:  # noqa: BLE001 - one bad message must not abort the run
                conn.rollback()
                failed += 1
                logger.error("fail  %s: %s", item.message.subject or item.message.message_id, exc)
                continue
            if status == "loaded":
                loaded += 1
            else:
                skipped += 1
        postgres_registry.finish_job(
            conn,
            job_id,
            status="partial" if failed else "completed",
            discovered=len(prepared.messages),
            loaded=loaded,
            skipped=skipped,
            failed=failed,
            errors=[],
        )
        conn.commit()
    print(f"Carregats {loaded}, saltats {skipped}, errors {failed}.")
    return failed


def _current_cursor(settings) -> int:
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        source_id = postgres_registry.ensure_source(
            conn,
            source_type="imap",
            source_name=settings.imap_user or "stage-imap",
            config={"mailbox": settings.imap_mailbox},
        )
        conn.commit()
        raw = postgres_registry.read_sync_cursor(conn, source_id)
    try:
        return int(raw or "0")
    except ValueError:
        return 0


def _advance_cursor(settings, uid: int) -> None:
    with postgres_registry.connect(settings) as conn:
        source_id = postgres_registry.ensure_source(
            conn,
            source_type="imap",
            source_name=settings.imap_user or "stage-imap",
            config={"mailbox": settings.imap_mailbox},
        )
        postgres_registry.write_sync_cursor(conn, source_id, str(uid))
        conn.commit()
    print(f"Cursor IMAP avançat fins a UID {uid}.")


def _print_dry_run(prepared, book_path: Path) -> None:
    print(f"Dry run ({book_path}). No s'escriu res.")
    print()
    for item in prepared.messages:
        message = item.message
        when = message.sent_at.date().isoformat() if message.sent_at else "????-??-??"
        print(f"  {when}  {message.subject or '(sense assumpte)'}")
        print(f"    de {message.sender_email}  ->  {', '.join(item.tags.tags)}")
        if item.context:
            print(f"    context: {item.context[:120]}")
        if message.attachments:
            print(
                "    adjunts: "
                + ", ".join(attachment.filename for attachment in message.attachments)
            )
    print()
    print(f"Missatges {len(prepared.messages)}")
    _print_unmapped(prepared.unmapped)


def _print_unmapped(unmapped: tuple[str, ...]) -> None:
    if not unmapped:
        return
    print()
    print("Adreces del domini sense etiqueta (no concedeixen accés):")
    for email in unmapped:
        print(f"  {email}")


if __name__ == "__main__":
    raise SystemExit(main())
