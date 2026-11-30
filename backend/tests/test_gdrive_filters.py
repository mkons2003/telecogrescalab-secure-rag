"""Year-folder and section-wrapper filters for Drive ingestion."""

from __future__ import annotations

from ingestion.gdrive.client import GDriveClient
from ingestion.gdrive.filters import (
    ChildAction,
    classify_children,
    folder_year,
    is_recent_year_folder,
)
from ingestion.gdrive.models import DriveFolder
from tests.test_gdrive_client import FakeService, document, folder


def test_folder_year_reads_academic_and_short_forms() -> None:
    assert folder_year("2024") == 2024
    assert folder_year("2024-25") == 2024
    assert folder_year("2023-2024") == 2023
    assert folder_year("Curs 2023/24") == 2023
    assert folder_year("Engresca_t_25") == 2025
    assert folder_year("Engresca_t _24") == 2024  # space before _YY
    assert folder_year("Bar_24") == 2024
    assert folder_year("23") == 2023
    assert folder_year("Actes") is None
    assert folder_year("Plantilles") is None


def test_recent_year_folder_threshold() -> None:
    assert is_recent_year_folder("2024", min_year=2024)
    assert is_recent_year_folder("Engresca_t_25", min_year=2024)
    assert not is_recent_year_folder("Engresca_t_23", min_year=2024)
    assert not is_recent_year_folder("2023-2024", min_year=2024)
    assert not is_recent_year_folder("Plantilles", min_year=2024)


def test_classify_enters_wrapper_when_no_year_siblings() -> None:
    actions = classify_children(["Engresca_t", "Plantilles"], min_year=2024)
    assert actions["Engresca_t"] is ChildAction.ENTER_SEEKING
    assert actions["Plantilles"] is ChildAction.ENTER_SEEKING


def test_classify_keeps_only_recent_years_on_year_shelf() -> None:
    actions = classify_children(
        ["Engresca_t_23", "Engresca_t_24", "Engresca_t_25", "Plantilles"],
        min_year=2024,
    )
    assert actions["Engresca_t_24"] is ChildAction.ENTER_YEAR
    assert actions["Engresca_t_25"] is ChildAction.ENTER_YEAR
    assert actions["Engresca_t_23"] is ChildAction.SKIP
    assert actions["Plantilles"] is ChildAction.SKIP


def test_classify_respects_max_year() -> None:
    assert is_recent_year_folder("2025", min_year=2024, max_year=2025)
    assert not is_recent_year_folder("2026", min_year=2024, max_year=2025)
    actions = classify_children(
        ["2024", "2025", "2026", "Plantilles"],
        min_year=2025,
        max_year=2025,
    )
    assert actions["2025"] is ChildAction.ENTER_YEAR
    assert actions["2024"] is ChildAction.SKIP
    assert actions["2026"] is ChildAction.SKIP
    assert actions["Plantilles"] is ChildAction.SKIP


def test_walk_enters_intermediate_then_filters_short_years() -> None:
    tree = {
        "root": [folder("f-eng", "ENGRESCA'T")],
        "f-eng": [
            document("d-loose", "notes.txt", "text/plain"),
            folder("f-wrap", "Engresca_t"),
        ],
        "f-wrap": [
            folder("f-23", "Engresca_t_23"),
            folder("f-25", "Engresca_t_25"),
            folder("f-tpl", "Plantilles"),
        ],
        "f-23": [document("d-old", "Acta 2023", "application/pdf")],
        "f-25": [
            document("d-new", "Acta 2025", "application/pdf"),
            folder("f-actes", "Actes"),
        ],
        "f-actes": [document("d-nested", "Acta nested", "application/pdf")],
        "f-tpl": [document("d-tpl", "Plantilla", "application/pdf")],
    }
    client = GDriveClient(FakeService(tree))
    # Apostrophe in ENGRESCA'T breaks the fake query parser; real Drive is fine.
    section = DriveFolder(id="f-eng", name="ENGRESCA'T", path="ENGRESCA'T")

    ingestible, skipped = [], []
    for drive_file, skip in client.walk(section, min_year=2024):
        (ingestible if drive_file else skipped).append(drive_file or skip)

    assert sorted(item.name for item in ingestible) == [
        "Acta 2025",
        "Acta nested",
    ]
    reasons = {item.file.name: item.reason for item in skipped}
    assert reasons["notes.txt"] == "outside year folder"
    assert "year folder before 2024" in reasons["Engresca_t_23"]
    assert reasons["Plantilles"] == "not a year folder"


def test_walk_still_filters_years_directly_under_section() -> None:
    tree = {
        "root": [folder("f-bar", "BAR")],
        "f-bar": [
            folder("f-2022", "2022"),
            folder("f-2024", "2024-25"),
        ],
        "f-2022": [document("d-old", "Acta 2022", "application/pdf")],
        "f-2024": [document("d-new", "Acta 2024", "application/pdf")],
    }
    client = GDriveClient(FakeService(tree))
    section = client.resolve_folder_path("BAR")
    names = [
        drive_file.name
        for drive_file, skip in client.walk(section, min_year=2024)
        if drive_file
    ]
    assert names == ["Acta 2024"]
