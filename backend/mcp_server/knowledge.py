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
from dataclasses import dataclass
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
  combina'ls en una sola resposta coherente; no et quedis amb el primer.
- Quan la pregunta demani una llista (cartell, artistes, horaris, opcions),
  enumera AMB PICS tot el que surti al context. Si hi ha una columna o
  criteri clar («OPCIÓ FINAL», «Preu CERT», horari intern), digues-lo i
  enumera tots els noms d'aquella columna, no només els primers.
- Si el context sembla parcial (falten files evidents), digues què falta;
  no inventis els forats ni diguis «no disponible» si ja tens una part útil.
- Quan hi hagi xifres o acords, digues-los amb la precisió del text (no
  arrodoneixis ni resumeixis tant que es perdi el detall).
- Acaba amb una línia «Fonts: …» amb els fitxers citats, separats per comes.
- Cada pregunta és independent: ignora qualsevol tema de conversa anterior.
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

# "Cartell" in Telecogresca slang usually means the artist lineup, not posters.
_LINEUP_ALIASES = "opcions cartell lineup artistes programació horaris opció final"

_TZ = ZoneInfo("Europe/Madrid")
_MONTHS = (
    "gener", "febrer", "març", "abril", "maig", "juny",
    "juliol", "agost", "setembre", "octubre", "novembre", "desembre",
)
_THREAD_ID = re.compile(r"^[0-9a-zA-Z_-]{8,64}$")
_YEAR_RE = re.compile(r"\b(20[2-3]\d)\b")
_GRESCA_RE = re.compile(
    r"telecogresca|teleco[\s\-]?gresca|\btgk\b|(?<![a-z])gresca(?![a-z])",
    re.IGNORECASE,
)
_FARRA_RE = re.compile(
    r"telecofarra|teleco[\s\-]?farra|(?<![a-z])farra(?![a-z])",
    re.IGNORECASE,
)
_EGK_RE = re.compile(r"\begk\b|engresca'?t|engrescat", re.IGNORECASE)
_FDD_RE = re.compile(r"\bfdd\b|festa\s+de\s+dia", re.IGNORECASE)
_LINEUP_RE = re.compile(
    r"\bcartell\b|line[\s\-]?up|programaci[oó]|artistes?\b",
    re.IGNORECASE,
)
_LINEUP_NOISE_RE = re.compile(
    r"encartellejad|cartells?\s+indicati|cartell\s+de\s+lavabos|cartells?\s+de\s+lavabo",
    re.IGNORECASE,
)
_PINNED_CHUNK_CAP = 20
_LEXICAL_LIMIT = 40
_SIBLING_LIMIT = 40
_SHEET_RE = re.compile(
    r"(?:SHEET|Pestanya)\s*:\s*([^|\]]+)",
    re.IGNORECASE,
)
_DECISION_RE = re.compile(
    r"\b(decid|acord|aprov|acta|reuni[oó]|rdj|rds)\b",
    re.IGNORECASE,
)
_SCHEDULE_RE = re.compile(r"\bhorari|hora\b|quan\b|calendari\b", re.IGNORECASE)
_SECTION_HINTS: tuple[tuple[str, str], ...] = (
    ("engrescat", r"\bengresca'?t\b|\begk\b|engrescat"),
    ("festadedia", r"\bfesta\s+de\s+dia\b|\bfdd\b|festadedia"),
    ("musica", r"\bm[uú]sica\b|\bcartell\b|\brider\b|\blineup\b"),
    ("marqueting", r"\bmarqu?eting\b|\bmkt\b|nota\s+de\s+premsa"),
    ("bar", r"\bbar\b"),
    ("catering", r"\bcatering\b|\bmen[uú]\b"),
    ("financament", r"\bfinan[çc]"),
    ("propaganda", r"\bpropaganda\b|encartellejad"),
    ("junta", r"\bjunta\b|\brdj\b"),
    ("totgresca", r"\btotgresca\b"),
)


@dataclass(frozen=True)
class EditionIntent:
    """Structured ask intent inferred from the current question only.

    Telecofarra is in December: Farra Y shares the academic course with
    Telecogresca Y+1. Preferred years are the ones to search first (Drive
    year-folder proxy via filename); related years are soft-boosted only.
    """

    preferred_years: tuple[int, ...] = ()
    related_years: tuple[int, ...] = ()
    event: str = ""
    answer_kind: str = "fact"  # lineup | schedule | decision | fact
    section_hint: str = ""
    wants_lineup: bool = False

    @property
    def active(self) -> bool:
        return bool(self.preferred_years)

    @property
    def needs_broad_context(self) -> bool:
        return self.answer_kind in {"lineup", "schedule"} or self.wants_lineup


class RetrievalError(RuntimeError):
    """Authorized retrieval could not complete."""


def academic_year(today: date) -> str:
    """Telecogresca courses run from September to August."""
    start = today.year if today.month >= 9 else today.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def parse_edition_intent(query: str) -> EditionIntent:
    """Infer years, event, section and answer kind from one standalone ask."""
    text = (query or "").strip()
    if not text:
        return EditionIntent()

    folded = text.casefold()
    years = tuple(int(match) for match in _YEAR_RE.findall(text))
    has_gresca = bool(_GRESCA_RE.search(text))
    has_farra = bool(_FARRA_RE.search(text))
    has_egk = bool(_EGK_RE.search(text))
    has_fdd = bool(_FDD_RE.search(text))
    wants_lineup = bool(_LINEUP_RE.search(text))

    if has_farra and not has_gresca:
        event = "farra"
    elif has_gresca and not has_farra:
        event = "gresca"
    elif has_farra and has_gresca:
        event = "farra" if folded.find("farra") < folded.find("gresca") else "gresca"
    elif has_egk:
        event = "egk"
    elif has_fdd:
        event = "fdd"
    elif years:
        event = "generic"
    else:
        event = ""

    preferred: list[int] = []
    related: list[int] = []
    for year in years:
        preferred.append(year)
        if event == "gresca":
            related.append(year - 1)
        elif event == "farra":
            related.append(year + 1)

    def _clean(values: list[int]) -> tuple[int, ...]:
        seen: set[int] = set()
        out: list[int] = []
        for value in values:
            if value < 2020 or value > 2039 or value in seen:
                continue
            seen.add(value)
            out.append(value)
        return tuple(out)

    if wants_lineup:
        answer_kind = "lineup"
    elif _SCHEDULE_RE.search(text):
        answer_kind = "schedule"
    elif _DECISION_RE.search(text):
        answer_kind = "decision"
    else:
        answer_kind = "fact"

    section_hint = ""
    if event == "egk":
        section_hint = "engrescat"
    elif event == "fdd":
        section_hint = "festadedia"
    elif event == "gresca" and wants_lineup:
        section_hint = "musica"
    else:
        for name, pattern in _SECTION_HINTS:
            if re.search(pattern, text, re.IGNORECASE):
                section_hint = name
                break

    return EditionIntent(
        preferred_years=_clean(preferred),
        related_years=_clean([y for y in related if y not in preferred]),
        event=event,
        answer_kind=answer_kind,
        section_hint=section_hint,
        wants_lineup=wants_lineup,
    )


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
    """Hybrid search + optional year lexical rescue + rerank + edition boost."""
    if not allowed_tags:
        raise RetrievalError("Refusing to search without a tag grant (INV-1).")
    if not query.strip():
        return []

    intent = parse_edition_intent(query)
    query_vector = embedder.embed([query])[0]
    hit_limit = max(top_k, candidates)
    if intent.active:
        # Wider net when a year is named: hybrid alone often fills with noise.
        hit_limit = max(hit_limit, candidates, top_k * 6)
    hits = hybrid_search(
        qdrant,
        settings.qdrant_collection,
        query_vector,
        encode(query),
        limit=hit_limit,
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

    with postgres_registry.connect(settings) as conn:
        rows = (
            postgres_registry.authorized_chunks(conn, ordered_ids, allowed_tags)
            if ordered_ids
            else []
        )
        lexical_rows = _lexical_rescue(conn, allowed_tags, intent)

        by_id = {str(row["chunk_id"]): row for row in rows}
        for row in lexical_rows:
            by_id.setdefault(str(row["chunk_id"]), row)

        retrieved: list[dict[str, Any]] = []
        seen: set[str] = set()
        # Lexical year hits first so the reranker always sees them.
        for row in lexical_rows:
            chunk_id = str(row["chunk_id"])
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            retrieved.append(_item(row, score=max(scores.get(chunk_id, 0.0), 0.55)))
        for chunk_id in ordered_ids:
            if chunk_id in seen:
                continue
            row = by_id.get(chunk_id)
            if row is None:
                continue
            seen.add(chunk_id)
            retrieved.append(_item(row, score=scores.get(chunk_id, 0.0)))

        if not retrieved:
            return []

        # Rerank over a broad pool, then apply edition/year boost for final cut.
        rerank_pool = max(top_k * 3, min(len(retrieved), 36))
        ranked = rerank(
            query,
            retrieved,
            top_n=rerank_pool,
            score_fn=score_fn,
            model=getattr(settings, "rerank_model", None),
        )
        boosted = _apply_edition_boost(ranked, intent)
        selected = boosted[:top_k]
        if intent.needs_broad_context:
            selected = _expand_siblings(
                conn,
                selected,
                allowed_tags,
                intent=intent,
                limit=max(top_k, _SIBLING_LIMIT),
            )
            return selected
    # Mail-thread neighbours only when we did not already widen a sheet/list.
    return _with_thread(settings, selected, allowed_tags)


def _lexical_rescue(
    conn, allowed_tags: Sequence[str], intent: EditionIntent
) -> list[dict[str, Any]]:
    if not intent.active:
        return []
    filename_needles, text_needles = _lexical_needles(intent)
    try:
        return postgres_registry.authorized_lexical_chunks(
            conn,
            allowed_tags,
            years=intent.preferred_years,
            filename_needles=filename_needles,
            text_needles=text_needles,
            limit=_LEXICAL_LIMIT,
        )
    except Exception:
        logger.warning("Lexical year rescue skipped", exc_info=True)
        return []


def _lexical_needles(intent: EditionIntent) -> tuple[tuple[str, ...], tuple[str, ...]]:
    files: list[str] = []
    texts: list[str] = []
    if intent.event == "gresca":
        files.extend(["telecogresca", "tgk", "música", "musica", "horaris"])
    elif intent.event == "farra":
        files.extend(["telecofarra", "farra"])
    elif intent.event == "egk":
        files.extend(["engresca", "egk", "engrescat"])
        texts.extend(["engresca", "egk"])
    elif intent.event == "fdd":
        files.extend(["festa de dia", "fdd", "festadedia"])
        texts.extend(["festa de dia", "fdd"])
    if intent.section_hint and intent.section_hint not in {
        "gresca",
        "farra",
        "generic",
    }:
        files.append(intent.section_hint)
    if intent.answer_kind == "lineup" or intent.wants_lineup:
        files.extend(["horaris", "música", "musica", "cartell", "nota de premsa"])
        texts.extend(
            [
                "opcions cartell",
                "opció final",
                "opcio final",
                "grup / dj",
                "lineup",
                "cartell",
            ]
        )
    elif intent.answer_kind == "schedule":
        files.extend(["horaris", "planning", "calendari"])
        texts.extend(["horari", "hora inici", "hora final"])
    elif intent.answer_kind == "decision":
        files.extend(["acta", "reunió", "reunio"])
        texts.extend(["es va acordar", "s'aprova", "decisió", "acord"])
    if not files and not texts:
        files.extend(["telecogresca", "telecofarra", "reunió", "acta"])
    return tuple(dict.fromkeys(files)), tuple(dict.fromkeys(texts))


def _sheet_name(text: str) -> str:
    match = _SHEET_RE.search(text or "")
    if not match:
        return ""
    return (match.group(1) or "").strip().casefold()


def _expand_siblings(
    conn,
    selected: Sequence[dict[str, Any]],
    allowed_tags: Sequence[str],
    *,
    intent: EditionIntent,
    limit: int,
) -> list[dict[str, Any]]:
    """Pull more rows from the same document/sheet so lists stay complete."""
    if not selected:
        return []
    seed = selected[0]
    document_id = str(seed.get("document_id") or "")
    if not document_id:
        return list(selected)
    sheet = _sheet_name(str(seed.get("text") or ""))
    try:
        rows = postgres_registry.authorized_sibling_chunks(
            conn,
            document_id,
            allowed_tags,
            sheet_hint=sheet,
            limit=_SIBLING_LIMIT,
        )
    except Exception:
        logger.warning("Sibling expansion skipped", exc_info=True)
        return list(selected)

    by_id = {str(item["chunk_id"]): dict(item) for item in selected}
    for row in rows:
        chunk_id = str(row["chunk_id"])
        if chunk_id in by_id:
            continue
        text = str(row.get("chunk_text") or "")
        if sheet and _sheet_name(text) and _sheet_name(text) != sheet:
            continue
        # Prefer lineup/final rows when that is what was asked.
        if intent.wants_lineup:
            fold = text.casefold()
            if sheet and "cartell" in sheet and "opció" not in fold and "opcio" not in fold:
                # Keep summary + option rows; skip unrelated sheets already filtered.
                pass
        by_id[chunk_id] = _item(row, score=float(seed.get("score") or 0.4))

    merged = list(selected)
    seen = {str(item["chunk_id"]) for item in merged}
    for chunk_id, item in by_id.items():
        if chunk_id in seen:
            continue
        merged.append(item)
        seen.add(chunk_id)
        if len(merged) >= limit:
            break
    return merged


def _apply_edition_boost(
    passages: Sequence[dict[str, Any]], intent: EditionIntent
) -> list[dict[str, Any]]:
    """Re-order reranked hits by calendar-year / lineup relevance."""
    if not passages:
        return []
    if not intent.active and not intent.wants_lineup:
        return list(passages)

    preferred = set(intent.preferred_years)
    related = set(intent.related_years)
    scored: list[dict[str, Any]] = []
    for passage in passages:
        copy = dict(passage)
        base = float(copy.get("rerank_score", copy.get("score") or 0.0))
        filename = str(copy.get("filename") or "")
        text = str(copy.get("text") or "")
        blob = f"{filename}\n{text}"
        fold_name = filename.casefold()
        fold_blob = blob.casefold()
        bonus = 0.0

        years_found = {int(match) for match in _YEAR_RE.findall(blob)}
        if preferred:
            if any(str(year) in filename for year in preferred):
                bonus += 0.40
            elif years_found & preferred:
                bonus += 0.18
            elif years_found & related:
                bonus += 0.05
            elif years_found and not (years_found & preferred) and not (
                years_found & related
            ):
                bonus -= 0.30

        if intent.wants_lineup:
            if "opcions cartell" in fold_blob or "opció final" in fold_blob:
                bonus += 0.55
            if "horaris" in fold_name and any(
                str(year) in filename for year in preferred or years_found
            ):
                bonus += 0.35
            if _LINEUP_NOISE_RE.search(blob) and "opcions cartell" not in fold_blob:
                bonus -= 0.50

        if intent.event == "gresca" and "telecogresca" in fold_name:
            bonus += 0.12
        if intent.event == "farra" and "farra" in fold_name:
            bonus += 0.12
        if intent.event == "egk" and (
            str(copy.get("tag") or "") == "engrescat"
            or "engresca" in fold_name
            or "egk" in fold_blob
        ):
            bonus += 0.25
        if intent.event == "fdd" and (
            str(copy.get("tag") or "") == "festadedia"
            or "festa de dia" in fold_blob
            or "fdd" in fold_blob
        ):
            bonus += 0.25
        if intent.section_hint and str(copy.get("tag") or "") == intent.section_hint:
            bonus += 0.15
        if intent.answer_kind == "decision":
            if "acta" in fold_name or "reunió" in fold_name or "reunio" in fold_name:
                bonus += 0.20
            if intent.wants_lineup is False and "xlsx" in fold_name:
                bonus -= 0.10

        copy["edition_bonus"] = bonus
        copy["rerank_score"] = base + bonus
        scored.append(copy)

    scored.sort(key=lambda item: float(item.get("rerank_score") or 0.0), reverse=True)

    if preferred:
        focused = [
            item
            for item in scored
            if any(
                str(year) in str(item.get("filename") or "")
                or str(year) in str(item.get("text") or "")
                for year in preferred
            )
            or float(item.get("edition_bonus") or 0.0) > 0.2
        ]
        # Keep year focus when we have enough signal; else fall back.
        if len(focused) >= max(3, min(6, len(scored) // 2)):
            return focused
    return scored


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
    expand: bool = True,
    follow_up: bool = False,
    previous_query: str = "",
) -> str:
    """Query sent to hybrid search.

    Each turn is standalone. `follow_up` / `previous_query` are ignored so an
    older topic cannot leak into a new ask.
    """
    _ = (follow_up, previous_query)
    base = query.strip()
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
    intent = parse_edition_intent(text)
    if intent.wants_lineup and "opcions cartell" not in folded:
        extras.append(_LINEUP_ALIASES)
        # Steer sparse/dense away from propaganda “encartellejades”.
        if intent.event in {"gresca", "farra", "egk", "generic"}:
            extras.append("música horaris telecogresca")
    if intent.preferred_years:
        # Keep the calendar year tokens explicit for BM25.
        for year in intent.preferred_years:
            token = str(year)
            if token not in folded:
                extras.append(token)
    if not extras:
        return text
    return f"{text} {' '.join(dict.fromkeys(extras))}".strip()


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
    today: date | None = None,
    follow_up: bool = False,
    previous_query: str = "",
    previous_answer: str = "",
) -> str:
    """Build the generation prompt. Isolated so tests can inspect it.

    Prior-turn arguments are ignored: each ask is answered alone.
    """
    _ = (follow_up, previous_query, previous_answer)
    today = today or datetime.now(_TZ).date()
    intent = parse_edition_intent(query)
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
    parts.append(f"Pregunta:\n{query.strip()}")
    if intent.answer_kind == "lineup":
        parts.append(
            "Aquesta pregunta demana una llista d'artistes o cartell. "
            "Si al context hi ha «OPCIÓ FINAL» o una nota de premsa del cartell, "
            "enumera TOTS els noms d'aquella font amb pics."
        )
    elif intent.answer_kind == "schedule":
        parts.append(
            "Aquesta pregunta demana horaris. Enumera cada artista o activitat "
            "amb l'hora que surti al context."
        )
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
    provider: str = "ollama",
    base_url: str | None = None,
    follow_up: bool = False,
    previous_query: str = "",
    previous_answer: str = "",
) -> str:
    """Produce the assistant reply that will be stored on the audit row.

    `provider=ollama` talks to a local OpenAI-compatible endpoint (chunks stay
    on Estornell). `provider=openai` uses the cloud API key as fallback.
    Prior-turn arguments are accepted but ignored.
    """
    _ = (follow_up, previous_query, previous_answer)
    if not retrieved:
        return (
            "La informació no és al magatzem de documents accessible per a "
            "aquest rol (no s'ha recuperat cap fragment autoritzat)."
        )

    from openai import OpenAI

    prompt = user_prompt(query, retrieved)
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
