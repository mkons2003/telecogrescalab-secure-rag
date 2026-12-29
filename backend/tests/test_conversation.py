"""Standalone asks: no prior-turn leakage into search or generation."""

from __future__ import annotations

from datetime import date

from mcp_server.knowledge import (
    academic_year,
    expand_search_query,
    merge_retrieved,
    normalize_conversation_id,
    parse_edition_intent,
    search_query_for_turn,
    user_prompt,
)


def test_search_query_ignores_follow_up_previous_topic() -> None:
    assert (
        search_query_for_turn(
            "explica-ho millor",
            follow_up=True,
            previous_query="Què es va acordar a totgresca?",
            expand=False,
        )
        == "explica-ho millor"
    )


def test_search_query_without_expand_is_literal() -> None:
    assert search_query_for_turn("explica-ho millor", expand=False) == "explica-ho millor"


def test_new_turn_ignores_stale_previous_query() -> None:
    assert (
        search_query_for_turn(
            "Qui porta catering?",
            follow_up=False,
            previous_query="Què es va acordar a totgresca?",
            expand=False,
        )
        == "Qui porta catering?"
    )


def test_merge_keeps_pinned_chunks_then_new_hits() -> None:
    pinned = [
        {"chunk_id": "a", "filename": "acta.pdf"},
        {"chunk_id": "b", "filename": "acta.pdf"},
    ]
    searched = [
        {"chunk_id": "a", "filename": "acta.pdf"},
        {"chunk_id": "c", "filename": "altre.pdf"},
        {"chunk_id": "d", "filename": "altre.pdf"},
    ]
    merged = merge_retrieved(pinned, searched, limit=2)
    assert [item["chunk_id"] for item in merged] == ["a", "b", "c", "d"]


def test_prompt_does_not_include_previous_turn() -> None:
    prompt = user_prompt(
        "no hi estic d'acord",
        [{"filename": "acta.pdf", "text": "Es va acordar ajornar-ho."}],
        follow_up=True,
        previous_query="Què es va acordar a totgresca?",
        previous_answer="Es va aprovar tot.",
    )
    assert "Pregunta anterior" not in prompt
    assert "Es va aprovar tot." not in prompt
    assert "no hi estic d'acord" in prompt
    assert "Es va acordar ajornar-ho." in prompt


def test_standalone_prompt_has_no_previous_turn() -> None:
    prompt = user_prompt(
        "Qui porta catering?",
        [{"filename": "food.pdf", "text": "Catering: Núria."}],
        follow_up=False,
        previous_query="totgresca",
        previous_answer="resposta vella",
    )
    assert "Pregunta anterior" not in prompt
    assert "resposta vella" not in prompt


def test_academic_year_turns_in_september() -> None:
    assert academic_year(date(2026, 8, 31)) == "2025-26"
    assert academic_year(date(2026, 9, 1)) == "2026-27"


def test_prompt_dates_today_and_each_source() -> None:
    prompt = user_prompt(
        "Quins patrocinis s'han fet als últims anys?",
        [
            {"filename": "patrocinis.docx", "text": "Estrella.", "modified_at": "2025-10-07"},
            {"filename": "sense_data.pdf", "text": "Res."},
        ],
        today=date(2026, 11, 16),
    )
    assert "Avui és el 16 de novembre de 2026" in prompt
    assert "curs actual de la Telecogresca és el 2026-27" in prompt
    assert "Font: patrocinis.docx (modificat: octubre 2025)" in prompt
    assert "Font: sense_data.pdf\n" in prompt


def test_expand_search_query_adds_gresca_aliases() -> None:
    expanded = expand_search_query("Què es va decidir a la FDD?")
    assert "festa de dia" in expanded.casefold()
    assert expand_search_query("Qui porta catering?") == "Qui porta catering?"


def test_expand_cartell_adds_lineup_terms() -> None:
    expanded = expand_search_query("quin es el cartell de la telecogresca 2025")
    fold = expanded.casefold()
    assert "opcions cartell" in fold
    assert "2025" in fold


def test_parse_edition_gresca_prefers_year_and_prior_farra() -> None:
    intent = parse_edition_intent("quin és el cartell de la telecogresca 2025")
    assert intent.preferred_years == (2025,)
    assert intent.related_years == (2024,)
    assert intent.event == "gresca"
    assert intent.wants_lineup
    assert intent.answer_kind == "lineup"
    assert intent.needs_broad_context


def test_parse_edition_farra_links_next_gresca() -> None:
    intent = parse_edition_intent("cartell telecofarra 2024")
    assert intent.preferred_years == (2024,)
    assert intent.related_years == (2025,)
    assert intent.event == "farra"


def test_parse_edition_egk_section_hint() -> None:
    intent = parse_edition_intent("com va anar l'engresca't 2025")
    assert intent.event == "egk"
    assert intent.section_hint == "engrescat"
    assert intent.preferred_years == (2025,)


def test_parse_edition_fdd_section_hint() -> None:
    intent = parse_edition_intent("què falta a festa de dia")
    assert intent.event == "fdd"
    assert intent.section_hint == "festadedia"


def test_search_query_expand_flag() -> None:
    assert (
        search_query_for_turn("parlem de la farra", expand=False)
        == "parlem de la farra"
    )
    assert "telecogresca" in search_query_for_turn(
        "parlem de la farra", expand=True
    ).casefold()


def test_blank_conversation_id_is_replaced() -> None:
    minted = normalize_conversation_id("")
    assert len(minted) >= 8
    assert minted != ""


def test_valid_conversation_id_is_kept() -> None:
    assert normalize_conversation_id("thread-catering-01") == "thread-catering-01"


def test_lineup_prompt_asks_for_full_list() -> None:
    prompt = user_prompt(
        "quin és el cartell de la telecogresca 2025",
        [{"filename": "Música 2025.xlsx", "text": "OPCIÓ FINAL > Grup / Dj is La Fúmiga."}],
    )
    assert "llista" in prompt.casefold() or "OPCIÓ FINAL" in prompt
