"""Drive discovery tests against a fake API, so no network or credentials.

These cover the logic that decides *what gets ingested*: path resolution,
recursion into subfolders, pagination, and the deliberate skips. Download and
extraction are covered in `test_gdrive_extraction.py`.
"""

from __future__ import annotations

import re

import pytest

from ingestion.gdrive.client import FolderNotFoundError, GDriveClient
from ingestion.gdrive.models import FOLDER_MIME, SHORTCUT_MIME

DOC_MIME = "application/vnd.google-apps.document"


class FakeFiles:
    """Implements only `files().list()`, which is all discovery uses."""

    def __init__(self, tree: dict[str, list[dict]], page_size: int = 100) -> None:
        self._tree = tree
        self._page_size = page_size
        self.queries: list[str] = []

    def list(self, **params):
        self.queries.append(params["q"])
        return FakeRequest(self._children_for(params), params, self._page_size)

    def _children_for(self, params: dict) -> list[dict]:
        query = params["q"]
        parent_match = re.search(r"'([^']+)' in parents", query)
        assert parent_match, f"query has no parent clause: {query}"
        children = self._tree.get(parent_match.group(1), [])

        name_match = re.search(r"name = '([^']+)'", query)
        if name_match and FOLDER_MIME in query:
            wanted = name_match.group(1)
            return [
                child
                for child in children
                if child["name"] == wanted and child["mimeType"] == FOLDER_MIME
            ]
        return children


class FakeRequest:
    def __init__(self, items: list[dict], params: dict, page_size: int) -> None:
        self._items = items
        self._params = params
        self._page_size = page_size

    def execute(self) -> dict:
        offset = int(self._params.get("pageToken") or 0)
        window = self._items[offset : offset + self._page_size]
        response: dict = {"files": window}
        if offset + self._page_size < len(self._items):
            response["nextPageToken"] = str(offset + self._page_size)
        return response


class FakeService:
    def __init__(self, tree: dict[str, list[dict]], page_size: int = 100) -> None:
        self._files = FakeFiles(tree, page_size)

    def files(self) -> FakeFiles:
        return self._files


def folder(file_id: str, name: str) -> dict:
    return {"id": file_id, "name": name, "mimeType": FOLDER_MIME}


def document(file_id: str, name: str, mime_type: str = DOC_MIME) -> dict:
    return {
        "id": file_id,
        "name": name,
        "mimeType": mime_type,
        "webViewLink": f"https://drive.google.com/file/d/{file_id}/view",
        "createdTime": "2026-01-01T00:00:00.000Z",
        "modifiedTime": "2026-01-02T00:00:00.000Z",
        "size": "2048",
    }


@pytest.fixture
def tree() -> dict[str, list[dict]]:
    return {
        "root": [folder("f-docs", "documents")],
        "f-docs": [folder("f-marti", "marti")],
        "f-marti": [
            document("d-1", "Acta 2026-01"),
            document("d-2", "Pressupost.pdf", "application/pdf"),
            folder("f-sub", "actes"),
            {"id": "s-1", "name": "Enllac", "mimeType": SHORTCUT_MIME},
            document("d-3", "Formulari", "application/vnd.google-apps.form"),
        ],
        "f-sub": [document("d-4", "Acta 2026-02")],
    }


def test_resolves_nested_folder_path(tree) -> None:
    client = GDriveClient(FakeService(tree))
    resolved = client.resolve_folder_path("documents/marti")
    assert resolved.id == "f-marti"
    assert resolved.path == "documents/marti"


def test_my_drive_aliases_are_stripped(tree) -> None:
    client = GDriveClient(FakeService(tree))
    for prefix in ("La meva unitat", "My Drive", "root"):
        assert client.resolve_folder_path(f"{prefix}/documents/marti").id == "f-marti"


def test_missing_segment_names_the_location(tree) -> None:
    client = GDriveClient(FakeService(tree))
    with pytest.raises(FolderNotFoundError, match="No folder named 'absent'"):
        client.resolve_folder_path("documents/absent")


def test_ambiguous_folder_name_is_refused() -> None:
    ambiguous = {
        "root": [folder("a-1", "documents"), folder("a-2", "documents")],
    }
    client = GDriveClient(FakeService(ambiguous))
    with pytest.raises(FolderNotFoundError, match="share the same"):
        client.resolve_folder_path("documents")


def test_walk_recurses_and_reports_skips(tree) -> None:
    client = GDriveClient(FakeService(tree))
    resolved = client.resolve_folder_path("documents/marti")

    ingestible, skipped = [], []
    for drive_file, skip in client.walk(resolved):
        (ingestible if drive_file else skipped).append(drive_file or skip)

    assert [item.name for item in ingestible] == [
        "Acta 2026-01",
        "Pressupost.pdf",
        "Acta 2026-02",
    ]
    assert {item.file.name: item.reason for item in skipped} == {
        "Enllac": "shortcut",
        "Formulari": "no export format for application/vnd.google-apps.form",
    }


def test_breadcrumbs_track_the_subfolder(tree) -> None:
    client = GDriveClient(FakeService(tree))
    resolved = client.resolve_folder_path("documents/marti")
    found = {
        drive_file.name: drive_file.folder_path
        for drive_file, skip in client.walk(resolved)
        if drive_file
    }
    assert found["Acta 2026-01"] == "marti"
    assert found["Acta 2026-02"] == "marti/actes"


def test_pagination_collects_every_page() -> None:
    many = {"root": [document(f"d-{i}", f"Doc {i}", "application/pdf") for i in range(7)]}
    client = GDriveClient(FakeService(many, page_size=3))
    resolved = client.resolve_folder_path("")
    assert sum(1 for drive_file, _ in client.walk(resolved) if drive_file) == 7
