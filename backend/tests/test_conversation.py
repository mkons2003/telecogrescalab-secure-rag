"""Follow-up turns: rewrite the search, pin only after RBAC, never trust chat as a source."""

from __future__ import annotations

from datetime import date

from mcp_server.knowledge import (
    academic_year,
    expand_search_query,
    merge_retrieved,
    normalize_conversation_id,
    search_query_for_turn,
    user_prompt,
)


def test_follow_up_search_keeps_the_previous_topic() -> None:
    assert (
        search_query_for_turn(
            "explica-ho millor",
            follow_up=True,
            previous_query="Què es va acordar a totgresca?",
        )
        == "Què es va acordar a totgresca? explica-ho millor"
    )


def test_follow_up_without_prior_question_is_standalone() -> None:
    assert (
        search_query_for_turn("explica-ho millor", follow_up=True, previous_query="")
        == "explica-ho millor"
    )


def test_new_turn_ignores_stale_previous_query() -> None:
    assert (
        search_query_for_turn(
            "Qui porta catering?",
            follow_up=False,
            previous_query="Què es va acordar a totgresca?",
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


def test_prompt_says_previous_answer_is_not_a_source() -> None:
    prompt = user_prompt(
        "no hi estic d'acord",
        [{"filename": "acta.pdf", "text": "Es va acordar ajornar-ho."}],
        follow_up=True,
        previous_query="Què es va acordar a totgresca?",
        previous_answer="Es va aprovar tot.",
    )
    assert "Pregunta anterior" in prompt
    assert "no és una font" in prompt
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


def test_search_query_expand_flag() -> None:
    assert (
        search_query_for_turn("parlem de la farra", follow_up=False, expand=False)
        == "parlem de la farra"
    )
    assert "telecogresca" in search_query_for_turn(
        "parlem de la farra", follow_up=False, expand=True
    ).casefold()


def test_blank_conversation_id_is_replaced() -> None:
    minted = normalize_conversation_id("")
    assert len(minted) >= 8
    assert minted != ""


def test_valid_conversation_id_is_kept() -> None:
    assert normalize_conversation_id("thread-catering-01") == "thread-catering-01"
