"""Offline/stage retrieval eval: each gold question is asked alone.

Usage on Estornell (inside the MCP container, PYTHONPATH=/app):

    python /app/scripts/eval_retrieval.py
    python /app/scripts/eval_retrieval.py --limit 3

Does not measure conversational follow-ups. Gold answers come from
tests/fixtures/eval_retrieval_gold.json — extend that file from Postgres,
never from model memory.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from config.settings import get_settings  # noqa: E402
from ingestion.embedding import build_embedder  # noqa: E402
from ingestion.loading import postgres_registry  # noqa: E402
from ingestion.loading import qdrant_index as vectors  # noqa: E402
from mcp_server.knowledge import (  # noqa: E402
    expand_search_query,
    generate_answer,
    search_authorized,
)

GOLD_PATH = BACKEND_ROOT / "tests" / "fixtures" / "eval_retrieval_gold.json"


def _tags_for_role(conn, role: str) -> list[str]:
    role = (role or "junta").casefold()
    with conn.cursor() as cur:
        if role == "junta":
            cur.execute("SELECT tag_name FROM document_tags ORDER BY 1")
            return [row[0] for row in cur.fetchall()]
        cur.execute(
            """
            SELECT t.tag_name
              FROM document_tags t
             WHERE t.tag_name = %s OR t.tag_name = 'totgresca'
             ORDER BY 1
            """,
            (role,),
        )
        return [row[0] for row in cur.fetchall()]


def _pass_case(case: dict, answer: str, chunks: list[dict]) -> tuple[bool, str]:
    fold_answer = answer.casefold()
    filenames = " | ".join(str(c.get("filename") or "") for c in chunks)
    tags = {str(c.get("tag") or "") for c in chunks}

    for needle in case.get("must_include") or []:
        if needle.casefold() not in fold_answer:
            return False, f"missing fact {needle!r}"
    any_facts = case.get("must_include_any") or []
    if any_facts and not any(n.casefold() in fold_answer for n in any_facts):
        return False, f"missing any of {any_facts!r}"
    any_files = case.get("must_include_any_filename") or []
    if any_files and not any(n.casefold() in filenames.casefold() for n in any_files):
        return False, f"missing filename any of {any_files!r}"
    for bad in case.get("forbid_filename_substrings") or []:
        if bad.casefold() in filenames.casefold():
            return False, f"forbidden filename {bad!r}"
    for bad_tag in case.get("forbid_tags") or []:
        if bad_tag in tags:
            return False, f"forbidden tag {bad_tag!r} in citations"
    if case.get("must_not_be_empty") and not chunks:
        return False, "empty retrieval"
    if case.get("must_not_be_empty") and "no és al magatzem" in fold_answer:
        return False, "empty answer"
    return True, "ok"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--gold", type=Path, default=GOLD_PATH)
    args = parser.parse_args()
    cases = json.loads(args.gold.read_text(encoding="utf-8"))
    if args.limit:
        cases = cases[: args.limit]

    settings = get_settings()
    client = vectors.build_client(settings)
    embedder = build_embedder(
        settings.embedding_model,
        api_key=settings.openai_api_key,
        dimensions=settings.embedding_dimensions or None,
    )

    rows = []
    with postgres_registry.connect(settings) as conn:
        for case in cases:
            tags = _tags_for_role(conn, case.get("role") or "junta")
            query = case["query"]
            hits = search_authorized(
                settings=settings,
                qdrant=client,
                query=expand_search_query(query),
                allowed_tags=tags,
                embedder=embedder,
                candidates=settings.retrieval_candidates,
                top_k=max(settings.retrieval_top_k, 24 if "cartell" in query.casefold() else settings.retrieval_top_k),
            )
            answer = generate_answer(
                query,
                hits,
                api_key=settings.openai_api_key,
                model=getattr(settings, "chat_model", None) or "gpt-4o-mini",
                provider=getattr(settings, "chat_provider", "openai"),
                base_url=getattr(settings, "ollama_base_url", None),
            )
            ok, reason = _pass_case(case, answer, hits)
            rows.append((case["id"], ok, reason, answer[:180].replace("\n", " ")))
            print(f"{'OK' if ok else 'FAIL':4} {case['id']}: {reason}")
            if not ok:
                print(f"     answer: {answer[:240].replace(chr(10), ' ')}")

    total = len(rows)
    hits = sum(1 for _, ok, _, _ in rows if ok)
    basic = [r for r, c in zip(rows, cases) if c.get("basic_edition")]
    basic_hits = sum(1 for _, ok, _, _ in basic if ok)
    print(f"\nScore: {hits}/{total} ({(100 * hits / total) if total else 0:.0f}%)")
    if basic:
        print(
            f"Basic edition: {basic_hits}/{len(basic)} "
            f"({(100 * basic_hits / len(basic)):.0f}%)"
        )
    return 0 if hits == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
