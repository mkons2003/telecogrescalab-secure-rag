"""Authorized retrieval used by MCP tools.

Every function here requires a non-empty `allowed_tags` list. Qdrant is
pre-filtered, then PostgreSQL re-checks the tag before any text is returned.
The LLM host never sees a chunk the caller's role cannot read.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ingestion.loading import postgres_registry
from ingestion.retrieval import encode, rerank
from ingestion.retrieval import search as hybrid_search
from ingestion.retrieval.filter import tag_filter

CHAT_MODEL = "gpt-4o-mini"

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
"""


class RetrievalError(RuntimeError):
    """Authorized retrieval could not complete."""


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
        retrieved.append(
            {
                "chunk_id": chunk_id,
                "document_id": str(row["document_id"]),
                "filename": row["filename"],
                "tag": row["tag_name"],
                "text": row["chunk_text"],
                "score": scores.get(chunk_id, 0.0),
            }
        )

    if not retrieved:
        return []
    return rerank(query, retrieved, top_n=top_k, score_fn=score_fn)


def generate_answer(query: str, retrieved: Sequence[dict[str, Any]], *, api_key: str) -> str:
    """Produce the assistant reply that will be stored on the audit row."""
    if not retrieved:
        return (
            "La informació no és al magatzem de documents accessible per a "
            "aquest rol (no s'ha recuperat cap fragment autoritzat)."
        )
    if not api_key:
        raise RetrievalError(
            "OPENAI_API_KEY is empty; cannot generate an audited answer."
        )

    from openai import OpenAI

    blocks = []
    for index, item in enumerate(retrieved, start=1):
        blocks.append(f"[{index}] Font: {item['filename']}\n{item['text'].strip()}")
    context = "\n\n".join(blocks)
    user_prompt = (
        f"Pregunta:\n{query}\n\n"
        f"Fragments recuperats:\n{context}\n\n"
        "Redacta la resposta seguint les normes del sistema. "
        "Cita les fonts pel nom de fitxer."
    )
    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=CHAT_MODEL,
        temperature=0.2,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )
    choice = response.choices[0].message.content
    return (choice or "").strip() or "(resposta buida)"
