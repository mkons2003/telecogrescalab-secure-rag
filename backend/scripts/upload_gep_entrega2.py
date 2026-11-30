"""Create a Google Doc of GEP Lliurament 2 and share it.

Uses a *write* token at secrets/gdrive-write-token.json so the read-only
ingestion token is not overwritten. Scope is drive.file (files this script
creates), not the whole Drive.
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO / ".env")

from config.settings import get_settings  # noqa: E402

WRITE_SCOPES = ("https://www.googleapis.com/auth/drive.file",)
WRITE_TOKEN = REPO / "secrets" / "gdrive-write-token.json"
SOURCE_MD = REPO / "docs" / "gep" / "entrega2_planificacio_temporal.md"
SHARE_WITH = "marticonstans@gmail.com"
DOC_TITLE = "GEP Lliurament 2 — Planificació temporal — Martí Constans"
EXISTING_DOC_ID = "160WviYS5QtsGyXUOo__QQKhKuwsJZaQ7NCVskO6SaJc"


def main() -> int:
    _render_gantt()
    markdown = SOURCE_MD.read_text(encoding="utf-8")
    docx_bytes = _docx_from_markdown(markdown)
    service = _drive_service()
    created = _upload_as_gdoc(service, docx_bytes)
    link = created.get("webViewLink") or f"https://docs.google.com/document/d/{created['id']}/edit"
    owner = (created.get("owners") or [{}])[0].get("emailAddress", "?")
    _ensure_shared(service, created["id"], SHARE_WITH, owner)
    print(f"Compte autenticat (propietari): {owner}")
    print(f"Document: {created.get('name')}")
    print(f"ID:       {created['id']}")
    print(f"Enllaç:   {link}")
    return 0


def _render_gantt() -> None:
    spec_path = REPO / "docs" / "gep" / "render_figura1_gantt.py"
    import importlib.util

    spec = importlib.util.spec_from_file_location("render_figura1_gantt", spec_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    module.render()


def _drive_service():
    settings = get_settings()
    secrets = REPO / settings.google_oauth_client_secrets
    creds = None
    if WRITE_TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(WRITE_TOKEN), list(WRITE_SCOPES))
    if creds and creds.valid:
        pass
    elif creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        WRITE_TOKEN.write_text(creds.to_json(), encoding="utf-8")
    else:
        if not secrets.exists():
            raise SystemExit(f"Falta el client OAuth a {secrets}")
        flow = InstalledAppFlow.from_client_secrets_file(str(secrets), list(WRITE_SCOPES))
        creds = flow.run_local_server(
            port=0,
            prompt="consent",
            authorization_prompt_message=(
                "Obre aquest URL al navegador D'AQUEST ordinador i accepta amb "
                f"{SHARE_WITH}:\n{{url}}\n"
            ),
        )
        WRITE_TOKEN.parent.mkdir(parents=True, exist_ok=True)
        WRITE_TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _upload_as_gdoc(service, docx_bytes: bytes) -> dict:
    media = MediaIoBaseUpload(
        io.BytesIO(docx_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        resumable=False,
    )
    fields = "id,name,webViewLink,owners(emailAddress)"
    if EXISTING_DOC_ID:
        return (
            service.files()
            .update(
                fileId=EXISTING_DOC_ID,
                media_body=media,
                fields=fields,
                supportsAllDrives=True,
            )
            .execute()
        )
    return (
        service.files()
        .create(
            body={"name": DOC_TITLE, "mimeType": "application/vnd.google-apps.document"},
            media_body=media,
            fields=fields,
            supportsAllDrives=True,
        )
        .execute()
    )


def _ensure_shared(service, file_id: str, email: str, owner: str) -> None:
    if owner.lower() == email.lower():
        return
    try:
        service.permissions().create(
            fileId=file_id,
            body={"type": "user", "role": "writer", "emailAddress": email},
            sendNotificationEmail=True,
            fields="id",
        ).execute()
    except Exception as exc:  # noqa: BLE001
        print(f"Avís: no s'ha pogut compartir automàticament ({exc})", file=sys.stderr)


def _docx_from_markdown(text: str) -> bytes:
    """Academic-looking DOCX. Mermaid blocks become a short caption, not code."""
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    for side in ("left_margin", "right_margin"):
        setattr(section, side, Cm(2.0))
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    style.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    pf = style.paragraph_format
    pf.space_after = Pt(6)
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
    pf.line_spacing = 1.15

    for i, name in enumerate(["Heading 1", "Heading 2"], start=1):
        hs = doc.styles[name]
        hs.font.name = "Calibri"
        hs.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
        hs.font.size = Pt(16 if i == 1 else 13)
        hs.font.bold = True

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run("Martí Constans — Lliurament 2 · Planificació temporal")
    run.font.size = Pt(9)
    run.italic = True

    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    in_code = False
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            in_code = not in_code
            i += 1
            continue
        if in_code:
            i += 1
            continue
        image = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", line.strip())
        if image:
            _add_image(doc, SOURCE_MD.parent / image.group(2))
            i += 1
            continue
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|", lines[i + 1]):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                if not re.match(r"^\|[\s:|-]+\|", lines[i]):
                    rows.append([c.strip() for c in lines[i].strip("|").split("|")])
                i += 1
            _add_table(doc, rows)
            continue
        if line.startswith("# "):
            p = doc.add_paragraph(line[2:].strip(), style="Heading 1")
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            i += 1
            continue
        if line.startswith("## "):
            doc.add_paragraph(line[3:].strip(), style="Heading 2")
            i += 1
            continue
        if line.strip() in {"---", ""}:
            i += 1
            continue
        if line.startswith("- "):
            _add_runs(doc.add_paragraph(style="List Bullet"), line[2:].strip())
            i += 1
            continue
        _add_runs(doc.add_paragraph(), line.strip())
        i += 1

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _add_image(doc: Document, path: Path) -> None:
    if not path.exists():
        p = doc.add_paragraph()
        r = p.add_run(f"(Falta la figura: {path.name})")
        r.italic = True
        return
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(path), width=Cm(17.0))
    doc.add_paragraph()


def _add_table(doc: Document, rows: list[list[str]]) -> None:
    if not rows:
        return
    width = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=width)
    table.style = "Table Grid"
    for ri, row in enumerate(rows):
        for ci in range(width):
            cell = table.rows[ri].cells[ci]
            cell.text = ""
            p = cell.paragraphs[0]
            _add_runs(p, row[ci] if ci < len(row) else "")
            for run in p.runs:
                run.font.size = Pt(9)
            if ri == 0:
                for run in p.runs:
                    run.bold = True
    doc.add_paragraph()


def _add_runs(paragraph, text: str) -> None:
    parts = re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)", text)
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("*") and part.endswith("*"):
            run = paragraph.add_run(part[1:-1])
            run.italic = True
        elif part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt(10)
        else:
            paragraph.add_run(part)


if __name__ == "__main__":
    raise SystemExit(main())
