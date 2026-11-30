"""Authorized retrieval used by MCP tools.

Every function here requires a non-empty `allowed_tags` list. Qdrant is
pre-filtered, then PostgreSQL re-checks the tag before any text is returned.
The LLM host never sees a chunk the caller's role cannot read.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

from ingestion.loading import postgres_registry
from ingestion.retrieval import encode, rerank
from ingestion.retrieval import search as hybrid_search
from ingestion.retrieval.filter import tag_filter

CHAT_MODEL = "qwen2.5:7b-instruct"

SYSTEM_PROMPT = """Ets l'assistent de consulta del corpus de Telecogresca.
Respon en el mateix idioma que la pregunta de l'usuari. Si no es pot determinar
l'idioma, respon en català.

Normes (fail-closed):
- Basa la resposta ÚNICAMENT en els fragments recuperats que se't passen.
- No inventis fets, noms, dates ni xifres que no apareguin al context.
- Cita el nom del fitxer font entre parèntesis quan facis servir un fragment
  (exemple: (Acta 2024-03.pdf)).
- Si el context no conté prou informació per respondre, digues-ho clarament:
  que la informació no és al magatzem de documents, i no completi amb
  coneixement general.
- Si el torn és un seguiment, el diàleg anterior només situa el tema. Els fets
  han de sortir dels fragments recuperats, no de la resposta anterior: aquella
  pot ser incompleta o errònia.
- Si els fragments són correus d'un mateix fil, mana el missatge més recent.
  Un «sí» només vol dir el que diu el missatge al qual respon.
- Si la pregunta parla d'un període («els últims anys», «aquest curs», «l'any
  passat»), calcula'l a partir de la data d'avui i del curs actual que se't
  donen, i digues quins anys has tingut en compte. Per datar un fragment, fes
  servir primer l'any que surti al text o al nom del fitxer; la data de
  modificació només indica quan es va tocar el document per última vegada.
  Si un fragment queda fora del període, no el comptis, o avisa que és antic.
  Ordena per any quan en surtin diversos.

Completesa (sense inventar):
- Explota TOTS els fragments útils: si n'hi ha diversos amb fets diferents,
  combina'ls en una sola resposta coherenta; no et quedis amb el primer.
- Quan la pregunta demani una llista, enumera amb pics tot el que surti al
  context (noms, dates, imports, decisions).
- Quan hi hagi xifres o acords, digues-los amb la precisió del text (no
  arrodoneixis ni resumeixis tant que es perdi el detall).
- Acaba amb una línia «Fonts: …» amb els fitxers citats, separats per comes.
"""

# Local lexicon: expands search without sending the query off-box.
_SEARCH_ALIASES: tuple[tuple[str, str], ...] = (
    ("fdd", "festa de dia"),
    ("festa de dia", "fdd"),
    ("egk", "engresca't engrescat"),
    ("engresca", "egk engrescat"),
    ("farra", "telecofarra telecogresca"),
    ("tgk", "telecogresca"),
    ("dcn", "diada cultura nacional"),
    ("rdj", "reunió de junta"),
    ("rds", "reunió de seccions"),
    ("finança", "finançament financament"),
    ("financa", "finançament financament"),
    ("mkt", "marqueting marketing"),
    ("multi", "multimedia"),
)

_TZ = ZoneInfo("Europe/Madrid")
_MONTHS = (
    "gener", "febrer", "març", "abril", "maig", "juny",
    "juliol", "agost", "setembre", "octubre", "novembre", "desembre",
)
_THREAD_ID = re.compile(r"^[0-9a-zA-Z_-]{8,64}$")
_PREVIOUS_ANSWER_CAP = 4000
_PINNED_CHUNK_CAP = 20


class RetrievalError(RuntimeError):
    """Authorized retrieval could not complete."""


def academic_year(today: date) -> str:
    """Telecogresca courses run from September to August."""
    start = today.year if today.month >= 9 else today.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def _modified(row: dict[str, Any]) -> str | None:
    value = row.get("external_modified_at")
    return value.date().isoformat() if isinstance(value, datetime) else None


def _date_label(iso_day: str | None) -> str:
    if not iso_day:
        return ""
    day = date.fromisoformat(iso_day)
    return f" (modificat: {_MONTHS[day.month - 1]} {day.year})"


def _item(row: dict[str, Any], *, score: float, pinned: bool = False) -> dict[str, Any]:
    item = {
        "chunk_id": str(row["chunk_id"]),
        "document_id": str(row["document_id"]),
        "filename": row["filename"],
        "tag": row["tag_name"],
        "text": row["chunk_text"],
        "modified_at": _modified(row),
        "score": score,
    }
    if pinned:
        item["pinned"] = True
    return item


def search_authorized(
    *,
    settings,
    qdrant,
    query: str,
    allowed_tags: Sequence[str],
    embedder,
    candidates: int,
    top_k: int,
    score_fn=None,
) -> list[dict[str, Any]]:
    """Hybrid search + rerank, then a PostgreSQL tag re-check on the hits."""
    if not allowed_tags:
        raise RetrievalError("Refusing to search without a tag grant (INV-1).")
    if not query.strip():
        return []

    query_vector = embedder.embed([query])[0]
    hits = hybrid_search(
        qdrant,
        settings.qdrant_collection,
        query_vector,
        encode(query),
        limit=max(top_k, candidates),
        query_filter=tag_filter(allowed_tags),
    )
    ordered_ids = [
        str(hit.payload.get("chunk_id") or "")
        for hit in hits
        if hit.payload and hit.payload.get("chunk_id")
    ]
    scores = {
        str(hit.payload.get("chunk_id")): float(hit.score)
        for hit in hits
        if hit.payload and hit.payload.get("chunk_id")
    }
    if not ordered_ids:
        return []

    with postgres_registry.connect(settings) as conn:
        rows = postgres_registry.authorized_chunks(conn, ordered_ids, allowed_tags)

    by_id = {str(row["chunk_id"]): row for row in rows}
    retrieved = []
    for chunk_id in ordered_ids:
        row = by_id.get(chunk_id)
        if row is None:
            continue
        retrieved.append(_item(row, score=scores.get(chunk_id, 0.0)))

    if not retrieved:
        return []
    ranked = rerank(
        query,
        retrieved,
        top_n=top_k,
        score_fn=score_fn,
        model=getattr(settings, "rerank_model", None),
    )
    return _with_thread(settings, ranked, allowed_tags)


def _with_thread(settings, retrieved: list[dict[str, Any]], allowed_tags: Sequence[str]) -> list[dict[str, Any]]:
    """Add neighbouring messages of the same thread, re-checked for this role.

    Failure here must not drop the hits that already passed the tag check:
    the neighbours are context, not the authorization decision.
    """
    document_ids = list(dict.fromkeys(item["document_id"] for item in retrieved))
    exclude = [item["chunk_id"] for item in retrieved]
    try:
        with postgres_registry.connect(settings) as conn:
            rows = postgres_registry.authorized_thread_chunks(
                conn, document_ids, allowed_tags, exclude, limit=6
            )
    except Exception:
        logger.warning("Thread expansion skipped", exc_info=True)
        return retrieved
    if not rows:
        return retrieved
    neighbours = [_item(row, score=0.0, pinned=True) for row in rows]
    return merge_retrieved(neighbours, retrieved, limit=len(retrieved))


def search_query_for_turn(
    query: str,
    *,
    follow_up: bool,
    previous_query: str = "",
    expand: bool = True,
) -> str:
    """Query sent to hybrid search. Follow-ups keep the previous topic."""
    current = query.strip()
    prior = previous_query.strip()
    if follow_up and prior:
        if current.casefold() in prior.casefold():
            base = prior
        else:
            base = f"{prior} {current}".strip()
    else:
        base = current
    return expand_search_query(base) if expand else base


def expand_search_query(query: str) -> str:
    """Append local Telecogresca aliases so hybrid search recalls more chunks.

    Pure string rewrite on Estornell — nothing leaves the host.
    """
    text = query.strip()
    if not text:
        return text
    folded = text.casefold()
    extras: list[str] = []
    for needle, expansion in _SEARCH_ALIASES:
        if needle in folded and expansion.casefold() not in folded:
            extras.append(expansion)
    if not extras:
        return text
    return f"{text} {' '.join(extras)}".strip()


def normalize_conversation_id(raw: str) -> str:
    """Accept a client thread id or mint a new UUID."""
    text = (raw or "").strip()
    if _THREAD_ID.fullmatch(text):
        return text
    return str(uuid.uuid4())


def load_pinned_chunks(
    *,
    settings,
    chunk_ids: Sequence[str],
    allowed_tags: Sequence[str],
) -> list[dict[str, Any]]:
    """Re-read last-turn chunks; drop any the current role may not see."""
    if not allowed_tags:
        raise RetrievalError("Refusing to load pinned chunks without a tag grant (INV-1).")
    cleaned: list[str] = []
    for raw in chunk_ids[:_PINNED_CHUNK_CAP]:
        try:
            cleaned.append(str(uuid.UUID(str(raw))))
        except ValueError:
            continue
    if not cleaned:
        return []
    with postgres_registry.connect(settings) as conn:
        rows = postgres_registry.authorized_chunks(conn, cleaned, allowed_tags)
    by_id = {str(row["chunk_id"]): row for row in rows}
    pinned = []
    for chunk_id in cleaned:
        row = by_id.get(chunk_id)
        if row is None:
            continue
        pinned.append(_item(row, score=1.0, pinned=True))
    return pinned


def merge_retrieved(
    pinned: Sequence[dict[str, Any]],
    searched: Sequence[dict[str, Any]],
    *,
    limit: int,
) -> list[dict[str, Any]]:
    """Keep authorized pinned chunks, then fill with new search hits."""
    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    for item in pinned:
        chunk_id = str(item.get("chunk_id") or "")
        if not chunk_id or chunk_id in seen:
            continue
        seen.add(chunk_id)
        merged.append(dict(item))
    extra = max(limit, 1)
    for item in searched:
        if len(merged) >= len(pinned) + extra:
            break
        chunk_id = str(item.get("chunk_id") or "")
        if not chunk_id or chunk_id in seen:
            continue
        seen.add(chunk_id)
        merged.append(dict(item))
    return merged


def user_prompt(
    query: str,
    retrieved: Sequence[dict[str, Any]],
    *,
    follow_up: bool = False,
    previous_query: str = "",
    previous_answer: str = "",
    today: date | None = None,
) -> str:
    """Build the generation prompt. Isolated so tests can inspect it."""
    today = today or datetime.now(_TZ).date()
    blocks = []
    for index, item in enumerate(retrieved, start=1):
        label = _date_label(item.get("modified_at"))
        blocks.append(f"[{index}] Font: {item['filename']}{label}\n{item['text'].strip()}")
    context = "\n\n".join(blocks)
    parts: list[str] = [
        f"Avui és el {today.day} de {_MONTHS[today.month - 1]} de {today.year}. "
        f"El curs actual de la Telecogresca és el {academic_year(today)}. "
        "Només si la pregunta demana un període relatiu («els últims anys», "
        "«l'any passat», «aquest curs»), comença dient quins cursos o anys has "
        "entès (per exemple: «Entenc els cursos 2024-25 i 2025-26.»). Si no en "
        "demana cap, no parlis de cursos."
    ]
    if follow_up and previous_query.strip():
        prior_answer = previous_answer.strip()[:_PREVIOUS_ANSWER_CAP]
        parts.append(f"Pregunta anterior:\n{previous_query.strip()}")
        if prior_answer:
            parts.append(
                "Resposta anterior (no és una font; pot ser incompleta "
                f"o errònia):\n{prior_answer}"
            )
        parts.append(f"Pregunta actual (seguiment):\n{query.strip()}")
    else:
        parts.append(f"Pregunta:\n{query.strip()}")
    parts.append(f"Fragments recuperats:\n{context}")
    parts.append(
        "Redacta la resposta seguint les normes del sistema. "
        "Cita les fonts pel nom de fitxer."
    )
    return "\n\n".join(parts)


def generate_answer(
    query: str,
    retrieved: Sequence[dict[str, Any]],
    *,
    api_key: str,
    model: str = CHAT_MODEL,
    follow_up: bool = False,
    previous_query: str = "",
    previous_answer: str = "",
    provider: str = "ollama",
    base_url: str | None = None,
) -> str:
    """Produce the assistant reply that will be stored on the audit row.

    `provider=ollama` talks to a local OpenAI-compatible endpoint (chunks stay
    on Estornell). `provider=openai` uses the cloud API key as fallback.
    """
    if not retrieved:
        return (
            "La informació no és al magatzem de documents accessible per a "
            "aquest rol (no s'ha recuperat cap fragment autoritzat)."
        )

    from openai import OpenAI

    prompt = user_prompt(
        query,
        retrieved,
        follow_up=follow_up,
        previous_query=previous_query,
        previous_answer=previous_answer,
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    kind = (provider or "ollama").strip().casefold()
    try:
        if kind == "ollama":
            client = OpenAI(
                api_key=api_key or "ollama",
                base_url=base_url or "http://ollama:11434/v1",
            )
        else:
            if not api_key:
                raise RetrievalError(
                    "OPENAI_API_KEY is empty; cannot generate an audited answer."
                )
            client = OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model=model or CHAT_MODEL,
            temperature=0.2,
            messages=messages,
        )
    except RetrievalError:
        raise
    except Exception as exc:  # noqa: BLE001 — surface host errors as RetrievalError
        raise RetrievalError(f"Chat provider {kind!r} failed: {exc}") from exc
    choice = response.choices[0].message.content
    return (choice or "").strip() or "(resposta buida)"
