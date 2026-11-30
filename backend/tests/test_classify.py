"""Section-folder and totgresca classification (fail closed)."""

from __future__ import annotations

from ingestion.loading.classify import TOTGRESCA_TAG, classify
from ingestion.loading.tags import build_policy


ROOT = "TFG/TELECOGRESCA-RAG"


def test_section_folder_becomes_the_tag() -> None:
    result = classify(
        f"{ROOT}/Propaganda/cartells/2026",
        filename="cartell.pdf",
        corpus_root=ROOT,
    )
    assert result.tag == "propaganda"
    assert result.section == "propaganda"
    assert not result.is_totgresca


def test_section_tag_is_folded_like_google_groups() -> None:
    result = classify(
        f"{ROOT}/IDENTITAT I GÈNERE/2024",
        filename="acta.pdf",
        corpus_root=ROOT,
    )
    assert result.tag == "identitatigenere"
    assert result.section == "identitatigenere"
    result = classify(
        f"{ROOT}/ENGRESCA'T/2025",
        filename="acta.pdf",
        corpus_root=ROOT,
    )
    assert result.tag == "engrescat"
    result = classify(
        f"{ROOT}/FINANÇAMENT/2024",
        filename="pressupost.xlsx",
        corpus_root=ROOT,
    )
    assert result.tag == "financament"
    assert classify(f"{ROOT}/INSTAL·LACIÓ/2024", corpus_root=ROOT).tag == "instalacio"
    assert classify(f"{ROOT}/SEGURETAT I LOGISTICA/2024", corpus_root=ROOT).tag == "seguretat"


def test_nested_junta_minutes_stay_junta() -> None:
    result = classify(
        f"{ROOT}/Junta/Actes/2025-03",
        filename="Acta junta març 2025.pdf",
        headings=("Ordre del dia", "Pressupost de la totgresca"),
        corpus_root=ROOT,
    )
    assert result.tag == "junta"
    assert not result.is_totgresca


def test_totgresques_folder_name_is_enough() -> None:
    result = classify(
        f"{ROOT}/JUNTA/ACTES/TOTGRESQUES",
        filename="Copia de Acta Totgresca 2026-02-18.docx",
        corpus_root=ROOT,
    )
    assert result.tag == TOTGRESCA_TAG
    assert result.section == "junta"
    assert result.is_totgresca
    result = classify(
        f"{ROOT}/Junta/Actes/Totgresca/2024",
        filename="acta.pdf",
        corpus_root=ROOT,
    )
    assert result.tag == TOTGRESCA_TAG
    assert result.section == "junta"
    assert result.is_totgresca


def test_totgresca_filename_when_the_folder_moved() -> None:
    result = classify(
        f"{ROOT}/Junta/Arxiu/2019",
        filename="Acta Totgresca 2019.docx",
        corpus_root=ROOT,
    )
    assert result.tag == TOTGRESCA_TAG
    assert result.is_totgresca


def test_body_mention_does_not_open_junta_minutes() -> None:
    result = classify(
        f"{ROOT}/Junta/Actes/ordinaries",
        filename="acta_junta_abril.pdf",
        headings=("Acta junta 12 abril",),
        corpus_root=ROOT,
    )
    assert result.tag == "junta"
    assert not result.is_totgresca


def test_short_totgresca_title_is_enough() -> None:
    result = classify(
        f"{ROOT}/Junta/Actes",
        filename="notes.docx",
        headings=("Acta Totgresca 2023", "Assistents"),
        corpus_root=ROOT,
    )
    assert result.tag == TOTGRESCA_TAG


def test_files_at_corpus_root_are_restricted() -> None:
    result = classify(ROOT, filename="readme.txt", corpus_root=ROOT)
    assert result.tag == "restricted"


def test_walk_already_inside_corpus_root() -> None:
    result = classify("TELECOGRESCA-RAG/Catering/proveidors", corpus_root=ROOT)
    assert result.tag == "catering"


def test_policy_without_corpus_root_keeps_the_restrictive_default() -> None:
    policy = build_policy(default_tag="restricted")
    assert policy.resolve("Junta/Actes/Totgresca") == "restricted"


def test_policy_with_corpus_root_classifies_sections() -> None:
    policy = build_policy(default_tag="restricted", corpus_root=ROOT)
    assert (
        policy.resolve(f"{ROOT}/Catering/menus", filename="menu.xlsx") == "catering"
    )
    assert (
        policy.resolve(
            f"{ROOT}/Junta/Actes/Totgresca", filename="acta.pdf"
        )
        == TOTGRESCA_TAG
    )


def test_explicit_folder_rules_still_win() -> None:
    policy = build_policy(
        default_tag="restricted",
        rules="actes=internal",
        corpus_root=ROOT,
    )
    assert policy.resolve(f"{ROOT}/Junta/Actes/Totgresca") == "internal"
