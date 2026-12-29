"""End-to-end RAG smoke test: embed, retrieve, join text, generate.

This is an operator script, not the MCP retrieval path. It talks to Qdrant and
PostgreSQL directly so the generation step can be exercised before the host
wires tools. It does not enforce RBAC; do not treat its answers as authorized.

    python backend/scripts/test_search.py
    python backend/scripts/test_search.py "Quin pressupost es va aprovar?"
    python backend/scripts/test_search.py --top-k 5 "Top Raices"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

from config.settings import get_settings  # noqa: E402
from ingestion.embedding import EmbeddingError, build_embedder  # noqa: E402
from ingestion.loading import postgres_registry  # noqa: E402
from ingestion.loading import qdrant_index as vectors  # noqa: E402
from ingestion.retrieval import encode, rerank  # noqa: E402
from ingestion.retrieval import search as hybrid_search  # noqa: E402
from ingestion.retrieval.rerank import RERANK_MODEL, RerankError  # noqa: E402

DEFAULT_QUERY = "Maria Verdaguer"
EMBEDDING_MODEL = "text-embedding-3-small"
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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "query",
        nargs="*",
        default=None,
        help=f"User query (default: {DEFAULT_QUERY!r})",
    )
    parser.add_argument(
        "--candidates",
        type=int,
        default=None,
        help="Hybrid candidates before reranking (default: RETRIEVAL_CANDIDATES)",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=None,
        help="Chunks kept after local reranking (default: RETRIEVAL_TOP_K)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    query = " ".join(args.query).strip() if args.query else DEFAULT_QUERY
    settings = get_settings()
    top_k = max(1, args.top_k or settings.retrieval_top_k)
    candidates = max(top_k, args.candidates or settings.retrieval_candidates)
    collection = settings.qdrant_collection

    try:
        embedder = build_embedder(
            EMBEDDING_MODEL,
            api_key=settings.openai_api_key,
            dimensions=settings.embedding_dimensions or None,
        )
        query_vector = embedder.embed([query])[0]
    except EmbeddingError as exc:
        print(f"ERROR  embedding: {exc}", file=sys.stderr)
        return 3

    client = vectors.build_client(settings)
    try:
        hits = hybrid_search(
            client,
            collection,
            query_vector,
            encode(query),
            limit=candidates,
        )
    except Exception as exc:  # noqa: BLE001 - CLI diagnostic script
        print(f"ERROR  hybrid search: {exc}", file=sys.stderr)
        return 3

    chunk_ids = [str(hit.payload.get("chunk_id") or "") for hit in hits]
    chunk_ids = [cid for cid in chunk_ids if cid]
    scores = {str(hit.payload.get("chunk_id")): float(hit.score) for hit in hits}

    if not chunk_ids:
        print("No s'ha recuperat cap fragment de Qdrant.")
        print()
        print("Resposta del model")
        print("------------------")
        print(
            "La informació no és al magatzem de documents "
            "(no s'ha recuperat cap fragment)."
        )
        return 0

    rows = _fetch_chunks(settings, chunk_ids)
    by_id = {str(row["chunk_id"]): row for row in rows}
    retrieved = []
    for cid in chunk_ids:
        row = by_id.get(cid)
        if row is None:
            continue
        retrieved.append(
            {
                "chunk_id": cid,
                "score": scores.get(cid, 0.0),
                "filename": row["filename"],
                "text": row["chunk_text"],
            }
        )

    try:
        chosen = rerank(query, retrieved, top_n=top_k)
    except RerankError as exc:
        print(f"ERROR  rerank: {exc}", file=sys.stderr)
        return 3

    _print_chunks(query, collection, retrieved, chosen)

    try:
        answer = _generate(query, chosen, api_key=settings.openai_api_key)
    except Exception as exc:  # noqa: BLE001 - CLI diagnostic script
        print(f"ERROR  generation: {exc}", file=sys.stderr)
        return 3

    print("Resposta del model")
    print("------------------")
    print(answer)
    print()
    return 0


def _fetch_chunks(settings, chunk_ids: list[str]) -> list[dict]:
    """Resolve Qdrant payload ids to chunk text and source filename."""
    sql = """
        SELECT dc.chunk_id, dc.chunk_text, d.filename
        FROM document_chunks dc
        JOIN documents d ON d.document_id = dc.document_id
        WHERE dc.chunk_id = ANY(%s)
          AND d.is_deleted = FALSE
    """
    with postgres_registry.connect(settings) as conn, conn.cursor() as cur:
        cur.execute(sql, (chunk_ids,))
        columns = [desc[0] for desc in cur.description]
        return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


def _generate(query: str, retrieved: list[dict], *, api_key: str) -> str:
    if not api_key:
        raise EmbeddingError(
            "OPENAI_API_KEY is empty; cannot call gpt-4o-mini. Set it in .env."
        )

    from openai import OpenAI

    context_blocks = []
    for index, item in enumerate(retrieved, start=1):
        context_blocks.append(
            f"[{index}] Font: {item['filename']}\n{item['text'].strip()}"
        )
    context = "\n\n".join(context_blocks) if context_blocks else "(cap fragment)"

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


def _print_chunks(
    query: str, collection: str, retrieved: list[dict], chosen: list[dict]
) -> None:
    print()
    print(f"Consulta            {query}")
    print(f"Embeddings          {EMBEDDING_MODEL} + bm25")
    print(f"Rerànquing          {RERANK_MODEL}")
    print(f"Generació           {CHAT_MODEL}")
    print(f"Col·lecció Qdrant   {collection}")
    print(f"Candidats híbrids   {len(retrieved)}")
    print(f"Després del rerank  {len(chosen)}")
    print()
    print("Candidats de la cerca híbrida")
    print("------------------------------")
    if not retrieved:
        print("  (cap)")
    for index, item in enumerate(retrieved, start=1):
        print(f"[{index}]  rrf={item['score']:.4f}  font={item['filename']}")
    print()
    print("Fragments enviats al model")
    print("--------------------------")
    if not chosen:
        print("  (cap fila a PostgreSQL per als chunk_id de Qdrant)")
        print()
        return
    for index, item in enumerate(chosen, start=1):
        excerpt = _excerpt(item["text"], 400)
        print(
            f"[{index}]  rrf={item['score']:.4f}  "
            f"rerank={item.get('rerank_score', 0):.4f}  font={item['filename']}"
        )
        print(f"     {excerpt}")
        print()


def _excerpt(text: str, limit: int) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


if __name__ == "__main__":
    raise SystemExit(main())
