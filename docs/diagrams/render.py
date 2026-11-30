"""Export every Mermaid diagram in `diagrames.md` to SVG, PNG, HTML and one PDF.

Each block must be preceded by `<!-- diagram: name -->`; that name becomes the
file name. The Markdown stays the single source: edit it, then re-run this.

    python docs/diagrams/render.py            # everything
    python docs/diagrams/render.py --pdf-only # reuse existing SVGs

Needs Node.js. The first run downloads `@mermaid-js/mermaid-cli` and a headless
Chromium through npx. The PDF is printed with a local Chrome or Edge.
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "diagrames.md"
EXPORT = HERE / "export"
MMD_DIR = EXPORT / "mmd"
PDF = EXPORT / "diagrames_TelecogRescaLab.pdf"
CLI = "@mermaid-js/mermaid-cli@11"
BROWSERS = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
)

_BLOCK = re.compile(
    r"<!--\s*diagram:\s*(?P<name>[\w-]+)\s*-->\s*```mermaid\n(?P<body>.*?)```",
    re.DOTALL,
)
_HEADING = re.compile(r"^##\s+(.+)$", re.MULTILINE)
_INLINE_CODE = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf-only", action="store_true")
    args = parser.parse_args()

    text = SOURCE.read_text(encoding="utf-8")
    diagrams = [
        (m.group("name"), _title_before(text, m.start()), m.group("body"))
        for m in _BLOCK.finditer(text)
    ]
    if not diagrams:
        print(f"Cap diagrama marcat a {SOURCE}.", file=sys.stderr)
        return 1

    if args.pdf_only:
        return _write_pdf(text, diagrams)

    npx = shutil.which("npx")
    if npx is None:
        print("npx no trobat: instal·la Node.js.", file=sys.stderr)
        return 1

    MMD_DIR.mkdir(parents=True, exist_ok=True)
    failed: list[str] = []
    for name, _, body in diagrams:
        mmd = MMD_DIR / f"{name}.mmd"
        mmd.write_text(body, encoding="utf-8")
        for ext, extra in (("svg", []), ("png", ["-s", "2"])):
            out = EXPORT / f"{name}.{ext}"
            cmd = [npx, "-y", "-p", CLI, "mmdc", "-q", "-i", str(mmd), "-o", str(out),
                   "-b", "white", *extra]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                failed.append(f"{name}.{ext}")
                print(f"ERROR {name}.{ext}\n{result.stderr.strip()}", file=sys.stderr)
            else:
                print(f"ok    {out.relative_to(HERE)}")

    _write_index(diagrams)
    print(f"ok    {(EXPORT / 'index.html').relative_to(HERE)}")
    if failed:
        print(f"{len(failed)} exportacions han fallat: {', '.join(failed)}", file=sys.stderr)
        return 1
    return _write_pdf(text, diagrams)


def _title_before(text: str, position: int) -> str:
    titles = _HEADING.findall(text[:position])
    return titles[-1].strip() if titles else ""


def _description_before(text: str, position: int) -> str:
    """Prose between the diagram's `##` heading and its marker comment."""
    headings = list(_HEADING.finditer(text[:position]))
    if not headings:
        return ""
    prose = text[headings[-1].end() : position].strip()
    paragraphs = [" ".join(p.split()) for p in prose.split("\n\n") if p.strip()]
    return "\n".join(f"<p>{_inline(paragraph)}</p>" for paragraph in paragraphs)


def _inline(markdown: str) -> str:
    escaped = html.escape(markdown)
    escaped = _INLINE_CODE.sub(r"<code>\1</code>", escaped)
    return _BOLD.sub(r"<strong>\1</strong>", escaped)


def _write_pdf(text: str, diagrams: list[tuple[str, str, str]]) -> int:
    """One landscape page per diagram, printed by a local Chromium browser.

    The PDF embeds every image, so it can be sent on its own.
    """
    browser = next((path for path in BROWSERS if path.is_file()), None)
    if browser is None:
        print("No s'ha trobat Chrome ni Edge per imprimir el PDF.", file=sys.stderr)
        return 1
    missing = [name for name, _, _ in diagrams if not (EXPORT / f"{name}.svg").is_file()]
    if missing:
        print(f"Falten SVG: {', '.join(missing)}. Executa sense --pdf-only.", file=sys.stderr)
        return 1

    positions = {m.group("name"): m.start() for m in _BLOCK.finditer(text)}
    toc = "\n".join(f"<li>{_inline(title)}</li>" for _, title, _ in diagrams)
    pages = "\n".join(
        f'<section class="page"><h2>{_inline(title)}</h2>'
        f'<div class="desc">{_description_before(text, positions[name])}</div>'
        f'<div class="figure"><img src="{(EXPORT / f"{name}.svg").as_uri()}"></div>'
        f"</section>"
        for name, title, _ in diagrams
    )
    document = f"""<!doctype html>
<html lang="ca">
<head>
<meta charset="utf-8">
<style>
@page {{ size: A4 landscape; margin: 12mm; }}
body {{ font-family: "Segoe UI", system-ui, sans-serif; color: #222; margin: 0; }}
.cover {{ height: 180mm; display: flex; flex-direction: column; justify-content: center; }}
.cover h1 {{ font-size: 28pt; margin: 0 0 4mm; }}
.cover .sub {{ font-size: 14pt; color: #555; margin: 0 0 10mm; }}
.cover ul {{ columns: 2; font-size: 11pt; line-height: 1.6; list-style: none; padding: 0; }}
.legend {{ font-size: 10pt; color: #555; margin-top: 8mm; }}
.page {{ page-break-before: always; height: 184mm; display: flex; flex-direction: column; }}
h2 {{ font-size: 16pt; margin: 0 0 2mm; }}
.desc p {{ font-size: 9.5pt; line-height: 1.35; margin: 0 0 1.5mm; color: #444; }}
code {{ font-family: Consolas, monospace; font-size: 9pt; background: #f3f3f3; padding: 0 2px; }}
.figure {{ flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center; margin-top: 2mm; }}
.figure img {{ max-width: 100%; max-height: 100%; object-fit: contain; }}
</style>
</head>
<body>
<section class="cover">
<h1>TelecogRescaLab Secure RAG</h1>
<p class="sub">Diagrames d'arquitectura, classes, eines i fluxos · Martí Constans · {date.today():%d/%m/%Y}</p>
<ul>{toc}</ul>
<p class="legend">Línia contínua: implementat. Línia discontínua i en gris: planificat
(correu, entorn de stage, web de proves).</p>
</section>
{pages}
</body>
</html>
"""
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "diagrames_print.html"
        page.write_text(document, encoding="utf-8")
        result = subprocess.run(
            [
                str(browser),
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                "--allow-file-access-from-files",
                f"--user-data-dir={Path(tmp) / 'profile'}",
                f"--print-to-pdf={PDF}",
                page.as_uri(),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
    if result.returncode != 0 or not PDF.is_file():
        print(f"No s'ha pogut imprimir el PDF.\n{result.stderr.strip()}", file=sys.stderr)
        return 1
    print(f"ok    {PDF.relative_to(HERE)}")
    return 0


def _write_index(diagrams: list[tuple[str, str, str]]) -> None:
    sections = "\n".join(
        f'<section id="{name}"><h2>{html.escape(title)}</h2>'
        f'<img src="{name}.svg" alt="{html.escape(title)}">'
        f'<p><a href="{name}.svg">SVG</a> · <a href="{name}.png">PNG</a> · '
        f'<a href="mmd/{name}.mmd">Mermaid</a></p></section>'
        for name, title, _ in diagrams
    )
    toc = "\n".join(
        f'<li><a href="#{name}">{html.escape(title)}</a></li>'
        for name, title, _ in diagrams
    )
    (EXPORT / "index.html").write_text(
        f"""<!doctype html>
<html lang="ca">
<head>
<meta charset="utf-8">
<title>Diagrames · TelecogRescaLab Secure RAG</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 1200px; margin: 2rem auto; padding: 0 1rem; color: #222; }}
section {{ margin: 3rem 0; border-top: 1px solid #ddd; padding-top: 1rem; }}
img {{ max-width: 100%; height: auto; border: 1px solid #eee; }}
a {{ color: #3367d6; }}
</style>
</head>
<body>
<h1>Diagrames del projecte</h1>
<p>Generat a partir de <code>docs/diagrams/diagrames.md</code>. Línia discontínua i gris: planificat.</p>
<ol>{toc}</ol>
{sections}
</body>
</html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main())
