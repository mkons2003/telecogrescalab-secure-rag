"""Export the L4 DOCX to a real ODT: table columns, widths, and embedded figures."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from odf.draw import Frame, Image
from odf.opendocument import OpenDocumentText
from odf.style import (
    GraphicProperties,
    ParagraphProperties,
    Style,
    TableCellProperties,
    TableColumnProperties,
    TableProperties,
    TextProperties,
)
from odf.table import Table, TableCell, TableColumn, TableRow
from odf.text import H, P, Span

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "GEP_Lliurament4_Document_final_Marti_Constans.docx"
OUT = ROOT / "GEP_Lliurament4_Document_final_Marti_Constans.odt"
GANTT = ROOT / "figura1_gantt.png"
PERT = ROOT / "figura2_pert.png"

PAGE_CM = 16.0


def _text(p) -> str:
    return "".join(run.text or "" for run in p.runs)


def _unique_cells(row):
    seen = set()
    out = []
    for cell in row.cells:
        key = id(cell._tc)
        if key in seen:
            continue
        seen.add(key)
        out.append(cell)
    return out


def convert(src: Path = SRC, dest: Path = OUT) -> Path:
    docx = Document(src)
    odt = OpenDocumentText()

    body = Style(name="Body", family="paragraph")
    body.addElement(
        ParagraphProperties(marginbottom="0.18cm", textalign="justify", linespacing="0.55cm")
    )
    body.addElement(TextProperties(fontsize="11pt", fontname="Calibri"))
    odt.styles.addElement(body)

    for level, size, before in ((1, "16pt", "0.5cm"), (2, "13pt", "0.35cm"), (3, "12pt", "0.25cm")):
        st = Style(name=f"H{level}", family="paragraph")
        st.addElement(
            ParagraphProperties(margintop=before, marginbottom="0.15cm", keepwithnext="always")
        )
        st.addElement(
            TextProperties(fontsize=size, fontweight="bold", color="#1F4E79", fontname="Calibri")
        )
        odt.styles.addElement(st)

    cap = Style(name="Caption", family="paragraph")
    cap.addElement(ParagraphProperties(textalign="center", margintop="0.1cm", marginbottom="0.35cm"))
    cap.addElement(TextProperties(fontsize="10pt", fontstyle="italic", fontname="Calibri"))
    odt.styles.addElement(cap)

    center = Style(name="Center", family="paragraph")
    center.addElement(ParagraphProperties(textalign="center", marginbottom="0.1cm"))
    odt.styles.addElement(center)

    th = Style(name="TH", family="table-cell")
    th.addElement(
        TableCellProperties(
            backgroundcolor="#1F4E79",
            padding="0.12cm",
            border="0.4pt solid #1F4E79",
            verticalalign="middle",
        )
    )
    odt.automaticstyles.addElement(th)
    td = Style(name="TD", family="table-cell")
    td.addElement(
        TableCellProperties(
            padding="0.12cm",
            border="0.4pt solid #8FA0B0",
            verticalalign="top",
            backgroundcolor="#FFFFFF",
        )
    )
    odt.automaticstyles.addElement(td)
    tdalt = Style(name="TDAlt", family="table-cell")
    tdalt.addElement(
        TableCellProperties(
            padding="0.12cm",
            border="0.4pt solid #8FA0B0",
            verticalalign="top",
            backgroundcolor="#F4F7FA",
        )
    )
    odt.automaticstyles.addElement(tdalt)

    tw = Style(name="THText", family="text")
    tw.addElement(TextProperties(color="#FFFFFF", fontsize="9pt", fontweight="bold", fontname="Calibri"))
    odt.automaticstyles.addElement(tw)
    tb = Style(name="TDText", family="text")
    tb.addElement(TextProperties(fontsize="9pt", fontname="Calibri", color="#1A1A1A"))
    odt.automaticstyles.addElement(tb)

    fr = Style(name="FrameImage", family="graphic")
    fr.addElement(
        GraphicProperties(
            wrap="none",
            horizontalpos="center",
            horizontalrel="paragraph",
            verticalpos="top",
            verticalrel="paragraph",
            mirror="none",
        )
    )
    odt.automaticstyles.addElement(fr)

    from docx.table import Table as DocxTable
    from docx.text.paragraph import Paragraph

    table_i = 0
    inserted = {"Figura 1": False, "Figura 2": False}
    after_ch4 = False

    def add_figure(kind: str) -> None:
        if inserted.get(kind):
            return
        path = GANTT if kind.startswith("Figura 1") else PERT
        if not path.exists():
            return
        width = 16.0
        height = 12.0 if kind.startswith("Figura 1") else 6.8
        href = odt.addPicture(str(path))
        frame = Frame(
            stylename=fr,
            width=f"{width}cm",
            height=f"{height}cm",
            anchortype="as-char",
            zindex="0",
        )
        frame.addElement(Image(href=href))
        pic = P(stylename="Center")
        pic.addElement(frame)
        odt.text.addElement(pic)
        inserted[kind] = True

    def emit_paragraph(p) -> None:
        nonlocal after_ch4
        style = p.style.name if p.style is not None else ""
        text = _text(p).strip()
        if not text:
            return
        if style.startswith("Heading 1"):
            if text.startswith("4."):
                after_ch4 = True
            odt.text.addElement(H(outlinelevel=1, stylename="H1", text=text))
        elif style.startswith("Heading 2"):
            odt.text.addElement(H(outlinelevel=2, stylename="H2", text=text))
        elif style.startswith("Heading 3"):
            odt.text.addElement(H(outlinelevel=3, stylename="H3", text=text))
        elif text.startswith("Figura 1"):
            if after_ch4:
                add_figure("Figura 1")
            odt.text.addElement(P(stylename="Caption", text=text))
        elif text.startswith("Figura 2"):
            if after_ch4:
                add_figure("Figura 2")
            odt.text.addElement(P(stylename="Caption", text=text))
        elif text.startswith("Taula "):
            odt.text.addElement(P(stylename="Caption", text=text))
        else:
            odt.text.addElement(P(stylename="Body", text=text))

    def emit_table(table: DocxTable) -> None:
        nonlocal table_i
        if not table.rows:
            return
        header = _unique_cells(table.rows[0])
        ncols = max(1, len(header))
        rows = []
        for row in table.rows:
            cells = _unique_cells(row)
            if len(cells) < ncols:
                cells = list(cells) + [None] * (ncols - len(cells))
            rows.append(cells[:ncols])

        table_i += 1
        tname = f"Tbl{table_i}"
        ts = Style(name=tname, family="table")
        ts.addElement(TableProperties(width=f"{PAGE_CM}cm", align="center"))
        odt.automaticstyles.addElement(ts)

        col_w = round(PAGE_CM / ncols, 3)
        t = Table(name=tname, stylename=tname)
        for c in range(ncols):
            cs_name = f"{tname}.C{c}"
            cs = Style(name=cs_name, family="table-column")
            cs.addElement(TableColumnProperties(columnwidth=f"{col_w}cm"))
            odt.automaticstyles.addElement(cs)
            t.addElement(TableColumn(stylename=cs_name))

        for r_i, cells in enumerate(rows):
            tr = TableRow()
            for cell in cells:
                is_hdr = r_i == 0
                cell_style = "TH" if is_hdr else ("TDAlt" if r_i % 2 == 0 else "TD")
                tc = TableCell(stylename=cell_style, valuetype="string")
                raw = (cell.text or "").replace("\n", " ").strip() if cell is not None else ""
                cell_p = P()
                cell_p.addElement(Span(stylename="THText" if is_hdr else "TDText", text=raw))
                tc.addElement(cell_p)
                tr.addElement(tc)
            t.addElement(tr)
        odt.text.addElement(t)
        odt.text.addElement(P(stylename="Body", text=""))

    for child in docx.element.body.iterchildren():
        if child.tag == qn("w:p"):
            emit_paragraph(Paragraph(child, docx))
        elif child.tag == qn("w:tbl"):
            emit_table(DocxTable(child, docx))

    # Figures belong in chapter 5, never as a fallback at the end.

    dest.parent.mkdir(parents=True, exist_ok=True)
    odt.save(str(dest))
    return dest


if __name__ == "__main__":
    print(convert())
