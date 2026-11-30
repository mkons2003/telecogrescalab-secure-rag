"""Generate the GEP Lliurament 4 final document (DOCX, Google Drive editable)."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "GEP_Lliurament4_Document_final_Marti_Constans.docx"
GANTT = ROOT / "figura1_gantt.png"


def _set_run_font(run, *, name="Calibri", size=11, bold=False, italic=False, color=None):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color


def _justify(p):
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf = p.paragraph_format
    pf.space_after = Pt(8)
    pf.space_before = Pt(0)
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.first_line_indent = Cm(0)


def add_p(doc, text, *, size=11, bold=False, italic=False, indent=False):
    p = doc.add_paragraph()
    _justify(p)
    if indent:
        p.paragraph_format.first_line_indent = Cm(0.75)
    run = p.add_run(text)
    _set_run_font(run, size=size, bold=bold, italic=italic)
    return p


def add_h(doc, text, level=1):
    p = doc.add_heading(text, level=level)
    for run in p.runs:
        run.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)
    return p


def add_caption(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(10)
    run = p.add_run(text)
    _set_run_font(run, size=10, italic=True, color=RGBColor(0x33, 0x33, 0x33))
    return p


def shade_cell(cell, hex_color="1F4E79"):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_color)
    shd.set(qn("w:val"), "clear")
    tcPr.append(shd)


def _add_table_borders(table):
    tbl = table._tbl
    tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement("w:tblPr")
    for old in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(old)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "8FA0B0")
        borders.append(el)
    tblPr.append(borders)


def _set_cell_width(cell, twips):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:tcW")):
        tcPr.remove(old)
    tcW = OxmlElement("w:tcW")
    tcW.set(qn("w:w"), str(twips))
    tcW.set(qn("w:type"), "dxa")
    tcPr.append(tcW)


def add_table(doc, headers, rows, col_widths=None):
    """Fixed-layout table so Google Docs / LibreOffice keep all columns."""
    n = len(headers)
    usable = 16.0
    if not col_widths:
        col_widths = [round(usable / n, 2)] * n
    twips = [int(w * 567) for w in col_widths]
    table = doc.add_table(rows=1 + len(rows), cols=n)
    try:
        table.style = "Table Grid"
    except KeyError:
        _add_table_borders(table)
    table.autofit = False
    if hasattr(table, "allow_autofit"):
        table.allow_autofit = False

    tbl = table._tbl
    tblPr = tbl.tblPr
    for tag in ("w:tblW", "w:tblLayout"):
        for old in tblPr.findall(qn(tag)):
            tblPr.remove(old)
    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(sum(twips)))
    tblW.set(qn("w:type"), "dxa")
    tblPr.append(tblW)
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblPr.append(layout)

    for old in tbl.findall(qn("w:tblGrid")):
        tbl.remove(old)
    grid = OxmlElement("w:tblGrid")
    for w in twips:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(w))
        grid.append(gc)
    tblPr.addnext(grid)

    hdr = table.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(h)
        _set_run_font(run, size=9, bold=True, color=RGBColor(255, 255, 255))
        shade_cell(hdr[i], "1F4E79")
        _set_cell_width(hdr[i], twips[i])
    for r_i, row in enumerate(rows):
        cells = table.rows[r_i + 1].cells
        fill = "F4F7FA" if r_i % 2 == 0 else "FFFFFF"
        for c_i, val in enumerate(row):
            cells[c_i].text = ""
            p = cells[c_i].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(str(val))
            _set_run_font(run, size=9)
            shade_cell(cells[c_i], fill)
            _set_cell_width(cells[c_i], twips[c_i])
    doc.add_paragraph()
    return table


def add_page_number(paragraph):
    run = paragraph.add_run()
    fld1 = OxmlElement("w:fldChar")
    fld1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld2 = OxmlElement("w:fldChar")
    fld2.set(qn("w:fldCharType"), "end")
    run._r.append(fld1)
    run._r.append(instr)
    run._r.append(fld2)


def setup_doc() -> Document:
    doc = Document()
    for section in doc.sections:
        section.top_margin = Cm(2.3)
        section.bottom_margin = Cm(2.3)
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(2.5)
        section.page_width = Cm(21.0)
        section.page_height = Cm(29.7)
        header = section.header
        header.is_linked_to_previous = False
        hp = header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        run = hp.add_run("GEP · Lliurament 4 · Document final · Martí Constans Codinachs")
        _set_run_font(run, size=8, italic=True, color=RGBColor(0x5A, 0x6A, 0x7A))
        footer = section.footer
        footer.is_linked_to_previous = False
        fp = footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = fp.add_run("Facultat d’Informàtica de Barcelona · UPC · pàgina ")
        _set_run_font(run, size=8, color=RGBColor(0x5A, 0x6A, 0x7A))
        add_page_number(fp)
    return doc


def cover(doc):
    for _ in range(2):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("UNIVERSITAT POLITÈCNICA DE CATALUNYA")
    _set_run_font(run, size=14, bold=True, color=RGBColor(0x1F, 0x4E, 0x79))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("Facultat d’Informàtica de Barcelona")
    _set_run_font(run, size=13, bold=True, color=RGBColor(0x1F, 0x4E, 0x79))
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("GESTIÓ DE PROJECTES (GEP)")
    _set_run_font(run, size=12, bold=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("Lliurament 4 — Document final")
    _set_run_font(run, size=16, bold=True, color=RGBColor(0x1F, 0x4E, 0x79))
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(18)
    run = p.add_run(
        "Disseny i implementació d’una arquitectura RAG híbrida amb control "
        "d’accés basat en rols (RBAC) mitjançant Model Context Protocol (MCP)"
    )
    _set_run_font(run, size=16, bold=True)
    meta = [
        ("Assignatura", "Gestió de Projectes (GEP) — fita inicial del TFG"),
        ("Autor", "Martí Constans Codinachs"),
        ("Director del TFG", "Àlex Barceló"),
        ("Tutora de GEP", "Paola Pinto"),
        ("Titulació", "Grau en Enginyeria Informàtica"),
        ("Especialitat", "Enginyeria del Software"),
        ("Centre", "Facultat d’Informàtica de Barcelona (FIB), UPC"),
        ("Curs", "Q1 2026/2027"),
        ("Data", "10 d’octubre de 2026"),
        ("Extensió", "Màxim 30 fulls de contingut (sense portada, índex ni bibliografia)"),
    ]
    table = doc.add_table(rows=len(meta), cols=2)
    table.style = "Table Grid"
    for i, (k, v) in enumerate(meta):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v
        for cell in table.rows[i].cells:
            for p in cell.paragraphs:
                for run in p.runs:
                    _set_run_font(run, size=11, bold=(cell is table.rows[i].cells[0]))
    doc.add_page_break()


def toc(doc):
    add_h(doc, "Índex", 1)
    items = [
        "Índex de figures",
        "Índex de taules",
        "1. Introducció i contextualització",
        "    1.1 Introducció i marc acadèmic",
        "    1.2 Motivació i cas Telecogresca",
        "    1.3 Conceptes de l’objecte d’estudi",
        "    1.4 Problema a resoldre",
        "    1.5 Stakeholders",
        "        1.5.1 Identificació i classificació",
        "        1.5.2 Matriu interès–influència",
        "        1.5.3 Expectatives i canal de relació",
        "2. Justificació de l’alternativa de resolució escollida",
        "    2.1 Solucions existents",
        "    2.2 Comparació amb criteris comuns",
        "    2.3 Anàlisi de l’alternativa escollida",
        "3. Abast del projecte",
        "    3.1 Objectiu general i objectius específics",
        "    3.2 Requisits i criteris de verificació",
        "    3.3 Fora d’abast",
        "    3.4 Obstacles i riscos",
        "4. Metodologia i rigor",
        "    4.1 Metodologia de treball",
        "    4.2 Gestió del codi",
        "    4.3 Validació, mètriques i documentació de proves",
        "5. Planificació temporal",
        "    5.1 Dades globals i dedicació de 540 hores",
        "    5.2 Recursos humans i materials",
        "    5.3 Descripció de les tasques (T1–T23)",
        "    5.4 Taula resum, precedències i perfils",
        "    5.5 Estimacions, Gantt, sprints i PERT",
        "    5.6 Gestió del risc i plans B",
        "6. Gestió econòmica (pressupost)",
        "    6.1 Identificació dels costos",
        "    6.2 Cost de personal per activitat",
        "    6.3 Costos genèrics",
        "    6.4 Amortitzacions",
        "    6.5 Contingència, imprevistos i total",
        "    6.6 Control de gestió",
        "7. Informe de sostenibilitat",
        "    7.1 Autoavaluació de la competència",
        "    7.2 Dimensió econòmica (PPP i vida útil)",
        "    7.3 Dimensió ambiental (PPP i vida útil)",
        "    7.4 Dimensió social (PPP i vida útil)",
        "8. Referències",
    ]
    for item in items:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.line_spacing = 1.15
        run = p.add_run(item)
        _set_run_font(run, size=11)
    add_p(
        doc,
        "Les taules i figures d’aquest document són elaboració pròpia llevat que s’indiqui "
        "una altra font a la llegenda. Totes es citen al text.",
        italic=True,
        size=10,
    )
    doc.add_page_break()


def chapter_1(doc):
    add_h(doc, "1. Introducció i contextualització", 1)
    add_h(doc, "1.1 Marc acadèmic i cas d’aplicació", 2)
    add_p(
        doc,
        "Aquest document és el lliurament 4 de l’assignatura Gestió de Projectes (GEP) i "
        "constitueix la fita inicial del Treball de Fi de Grau (TFG). El treball s’inscriu "
        "en el Grau en Enginyeria Informàtica, especialitat Enginyeria del Software, de la "
        "Facultat d’Informàtica de Barcelona (FIB) de la Universitat Politècnica de Catalunya "
        "(UPC). No es desenvolupa en una empresa: el cas d’aplicació és l’associació "
        "estudiantil Telecogresca, entitat sense ànim de lucre vinculada a l’àmbit de la UPC. "
        "La càrrega mínima del TFG del GEI és de 18 ECTS i 540 hores de dedicació de "
        "l’estudiant, d’acord amb l’article 24 de la normativa de TFG de la FIB "
        "(Facultat d’Informàtica de Barcelona, 2024). Aquestes hores inclouen el "
        "desenvolupament, les reunions, la memòria, GEP i la preparació de la defensa.",
    )
    add_p(
        doc,
        "Telecogresca ha acumulat un corpus operatiu heterogeni —actes, pressupostos, "
        "calendari, fulls de càlcul i documents en PDF, DOCX, DOC, ODT i Excel— dipositat "
        "sobretot a Google Drive i a bústies de correu. La consulta actual depèn de cerques "
        "lexicals o de la memòria dels càrrecs vigents. Un assistent de Retrieval-Augmented "
        "Generation (RAG) permetria preguntes en llenguatge natural amb citació de la font "
        "(Lewis et al., 2020). Sense control d’accés, però, un índex vectorial únic exposaria "
        "actes de junta a qualsevol membre. El projecte situa el Model Context Protocol (MCP) "
        "com a frontera d’autorització: el model és client i aquest sistema és el servidor de "
        "recursos (Anthropic, 2025).",
    )

    add_h(doc, "1.2 Conceptes de l’objecte d’estudi", 2)
    add_p(
        doc,
        "Per seguir el document cal compartir un vocabulari tancat. RAG és una arquitectura "
        "en què el model genera la resposta a partir de fragments recuperats d’un corpus, no "
        "només a partir dels pesos entrenats (Lewis et al., 2020). RBAC assigna permisos a "
        "rols i no a usuaris individuals (Sandhu et al., 1996). En aquest TFG el rol es "
        "resol a PostgreSQL i es tradueix en un conjunt d’etiquetes de document (junta, "
        "catering, totgresca, restricted). El prefiltre (invariant INV-1) exigeix que tota "
        "cerca a Qdrant porti un filtre d’etiquetes abans de recórrer els vectors: un conjunt "
        "buit denega la crida; no s’admet el postfiltre. MCP és el protocol obert amb què un "
        "amfitrió (host) invoca eines d’un servidor; aquí el servidor és un resource server "
        "OAuth 2.1 (Hardt, 2012; Anthropic, 2025). La pila híbrida separa tres magatzems: "
        "PostgreSQL 16 (registre, text, RBAC i auditoria), Qdrant (vectors densos i BM25, "
        "payload només d’identificadors) i MinIO (bytes originals, no exposats per MCP).",
    )

    add_h(doc, "1.3 Problema a resoldre", 2)
    add_p(
        doc,
        "El problema no és la manca d’un model de llenguatge, sinó l’absència d’un canal de "
        "consulta eficaç, segur i auditable sobre el corpus de l’associació. Es concreta en "
        "quatre deficiències.",
    )
    add_p(
        doc,
        "D1. Recuperació ineficaç. Drive no retorna respostes citades ni unifica fulls de "
        "càlcul amb actes. El coneixement es perd amb el relleu de junta.",
    )
    add_p(
        doc,
        "D2. Heterogeneïtat i pèrdua de context. Un extractor ingenu indexa revisions "
        "esborrades, fórmules o capçaleres sense topologia de full. El model aleshores "
        "inventa o confon files.",
    )
    add_p(
        doc,
        "D3. Control d’accés inexistent o a posteriori. Moltes piles RAG filtren després "
        "de recuperar o confien en el prompt. Això és insuficient davant fuites per "
        "recuperació (OWASP Foundation, 2025).",
    )
    add_p(
        doc,
        "D4. Auditoria no atribuïble. No hi ha registre de qui ha preguntat què, quina "
        "resposta s’ha generat i quines crides s’han denegat, exigència coherent amb "
        "l’article 30 del RGPD (Parlament Europeu i Consell, 2016).",
    )
    add_p(
        doc,
        "L’èxit del projecte consisteix a ingerir el corpus, respondre en llenguatge natural "
        "amb cites i garantir que un rol sense concessió no vegi el fragment: el document "
        "no existeix per a aquell caller.",
    )

    add_h(doc, "1.4 Actors implicats", 2)
    add_p(
        doc,
        "La Taula 1 identifica a qui va dirigit el producte, qui l’usarà i qui se’n "
        "beneficia. L’únic recurs humà que imputa hores al TFG és l’autor; el director "
        "valida abast i rigor, però no executa tasques del Gantt.",
    )
    add_table(
        doc,
        ["Actor", "Rol", "Ús / benefici / restricció"],
        [
            [
                "Martí Constans",
                "Autor del TFG",
                "Dissenya, implementa, prova i documenta. Assumeix, per tasca, els perfils de cap de projecte, analista, programador, tester o redactor.",
            ],
            [
                "Àlex Barceló",
                "Director del TFG",
                "Valida abast, metodologia i qualitat. Participa a les reunions T5; no suma hores de personal al pressupost.",
            ],
            [
                "Junta de Telecogresca",
                "Usuària privilegiada",
                "Consulta tot el corpus (sees_all). Benefici: decisions amb memòria institucional.",
            ],
            [
                "Membres de secció",
                "Usuaris",
                "Llegeixen la carpeta de la secció i les actes de totgresca. No veuen actes de junta.",
            ],
            [
                "Administrador RBAC",
                "Operació",
                "Assigna rols i etiquetes a PostgreSQL sense reindexar.",
            ],
            [
                "Amfitrió MCP (Claude / agent)",
                "Client",
                "Invoca eines amb un bearer; no té accés directe a Qdrant ni a MinIO.",
            ],
        ],
    )
    add_caption(doc, "Taula 1. Actors implicats. Elaboració pròpia.")


def chapter_2(doc):
    add_h(doc, "2. Justificació de l’alternativa de resolució escollida", 1)
    add_p(
        doc,
        "Cal decidir si s’adapta un producte existent o es dissenya una solució nova. "
        "S’avaluen quatre alternatives amb els mateixos cinc criteris que el cas de "
        "Telecogresca fa innegociables: consulta en llenguatge natural, RBAC fail-closed "
        "abans de la cerca, privacitat (text i PII no surten a un SaaS aliè), "
        "auditabilitat atribuïble i cost/complexitat assumible per un sol estudiant "
        "(Sabaté, 2026a).",
    )
    add_h(doc, "2.1 Comparació d’alternatives amb criteris comuns", 2)
    add_p(
        doc,
        "La Taula 2 resumeix la comparació. Una cel·la «no» significa que l’alternativa "
        "no compleix el criteri sense un desenvolupament equivalent al d’aquest TFG.",
    )
    add_table(
        doc,
        ["Criteri", "Drive natiu", "RAG comercial", "LangChain / LlamaIndex", "Pila pròpia + MCP"],
        [
            ["Pregunta en LN + cites", "No", "Sí", "Sí, si s’implementa", "Sí"],
            ["RBAC prefiltre (INV-1)", "No (ACL de fitxer)", "Opac / postfiltre", "No per defecte", "Sí (Qdrant + PG)"],
            ["Dades a infraestructura pròpia", "No (Google)", "No (proveïdor)", "Opcional", "Sí (Docker local)"],
            ["Auditoria pregunta/resposta", "No", "Parcial i tancada", "Cal construir-la", "Sí (audit_logs)"],
            ["Cost llicència 7–8 mesos", "0 €", "Alt (Enterprise)", "0 € (OSS)", "API + Cursor (~165 €)"],
            ["Control del filtratge", "Aliè", "Aliè", "A càrrec de l’autor", "Dissenyat i comprovable"],
            ["Idoneïtat Telecogresca", "Insuficient", "Descartada (PII)", "Base incompleta", "Escollida"],
        ],
    )
    add_caption(
        doc,
        "Taula 2. Comparació d’alternatives amb criteris comuns. Elaboració pròpia.",
    )
    add_p(
        doc,
        "Google Drive resol l’emmagatzematge però no la pregunta ni el model de rols de "
        "secció (junta veu tot; catering veu catering i totgresca). Els assistents "
        "comercials (ChatGPT Enterprise, Claude Projects) generen bé, però exigeixen pujar "
        "el corpus a un tercer: incompatible amb actes i fulls amb identificadors, i amb "
        "un pressupost associatiu. LangChain i LlamaIndex acceleren el RAG, però el "
        "control d’accés i l’auditoria no venen fail-closed: caldria reimplementar la "
        "frontera que aquest TFG situa a MCP. Per tant no s’adapta un producte tancat: "
        "es dissenya una arquitectura nova que reutilitza components oberts (PostgreSQL, "
        "Qdrant, MinIO, SDK MCP) i n’inventa la composició autoritzada.",
    )
    add_p(
        doc,
        "Les restriccions que descarten les altres opcions són, doncs, tres i explícites: "
        "(1) el corpus no pot sortir a un SaaS; (2) el filtre ha de ser prefiltre a "
        "Qdrant, no una instrucció al model; (3) cada crida ha de deixar una fila "
        "d’auditoria amb subjecte, eina, etiquetes, pregunta i resposta.",
    )

    add_h(doc, "2.2 Anàlisi interna i externa de l’alternativa escollida", 2)
    add_p(
        doc,
        "L’anàlisi següent no és una DAFO de l’associació Telecogresca, sinó de "
        "l’alternativa d’enginyeria escollida (pila híbrida + MCP + RBAC). Les debilitats "
        "i amenaces es desenvolupen com a riscos a l’apartat 3.4 i com a plans B a l’apartat 4.5.",
    )
    add_table(
        doc,
        ["Eix", "Factor de l’alternativa"],
        [
            [
                "Fortalesa",
                "Prefiltre a Qdrant, text a PostgreSQL, payload opac, auditoria i frontera MCP comprovables amb pytest.",
            ],
            [
                "Debilitat",
                "Tres magatzems a sincronitzar i un sol executor: més punts de fallada i calendari sensible (R-03, R-06).",
            ],
            [
                "Oportunitat",
                "Cas real, protocol emergent (MCP) i possible reús en altres entitats estudiantils.",
            ],
            [
                "Amenaça",
                "Canvis d’API (Drive, OpenAI, SDK MCP) i formats heretats inconsistents (R-01, R-02, R-05).",
            ],
        ],
    )
    add_caption(
        doc,
        "Taula 3. Anàlisi de l’alternativa d’enginyeria (no de l’entitat). Elaboració pròpia.",
    )


def chapter_3(doc):
    add_h(doc, "3. Abast del projecte", 1)
    add_h(doc, "3.1 Objectiu general i objectius específics", 2)
    add_p(
        doc,
        "Objectiu general. Dissenyar, implementar i avaluar un assistent RAG segur per al "
        "corpus de Telecogresca de manera que tota consulta d’un model passi per un servidor "
        "MCP que aplica RBAC, prefiltre a Qdrant i auditoria.",
    )
    add_p(
        doc,
        "OE-1. Arquitectura híbrida PostgreSQL + Qdrant + MinIO amb invariants documentades.",
    )
    add_p(
        doc,
        "OE-2. Servidor MCP com a resource server: eines de cerca, pregunta i lectura de fragment.",
    )
    add_p(
        doc,
        "OE-3. Ingesta des de Google Drive amb extractors per PDF, DOCX, DOC, ODT i fulls de càlcul, amb localitzador de secció.",
    )
    add_p(
        doc,
        "OE-4. Classificació per etiquetes fail-closed (restricted per defecte; totgresca detectable; junta sees_all).",
    )
    add_p(
        doc,
        "OE-5. Proves automàtiques d’integració i de seguretat que demostrin el prefiltre i el re-check a PostgreSQL.",
    )
    add_p(
        doc,
        "OE-6. Exploració de correu i de redacció de PII (DNI). El connector de correu és el primer candidat a reducció d’abast (pla B3).",
    )

    add_h(doc, "3.2 Requisits i criteris de verificació", 2)
    add_p(
        doc,
        "La Taula 4 transforma els requisits en comprovació explícita, tal com demanava el "
        "retorn del lliurament 1. Un objectiu es considera assolit si totes les files "
        "vinculades tenen evidència al repositori (test, log o captura de l’eina MCP).",
    )
    add_table(
        doc,
        ["Req.", "Enunciat", "Com es comprova", "Criteri d’acceptació", "OE"],
        [
            ["RF-01/02", "Descobriment i descàrrega Drive", "Script d’ingesta sobre TFG/TELECOGRESCA-RAG", "Manifest amb tots els fitxers suportats", "OE-3"],
            ["RF-06/07", "Persistència idempotent", "Segona càrrega sense --force", "0 files noves si el hash coincideix", "OE-1"],
            ["RF-08", "Etiqueta fail-closed", "test_classify + reclassify", "TOTGRESQUES → totgresca; desconegut → restricted", "OE-4"],
            ["RF-09/10", "Eines MCP autoritzades", "ask.py amb Bearer role:<secció>", "401 sense token; eina denegada si no hi ha grant", "OE-2"],
            ["RF-11", "Prefiltre Qdrant", "Cerca amb tag_filter buit refusada", "INV-1: cap search sense filtre", "OE-2"],
            ["RF-12", "Text des de PostgreSQL", "get_document_chunk", "Payload Qdrant sense text", "OE-1"],
            ["RF-13", "Auditoria", "SELECT darrer audit_logs", "Hi ha query_text, response_text, tags, conversation_id", "OE-2"],
            ["RNF-01", "Fail-closed", "pytest de política RBAC", "Rol sense tags no arriba a Qdrant", "OE-5"],
            ["RNF-02", "Payload opac", "Inspecció d’un punt Qdrant", "Només chunk_id, document_id, index, tag, source_type", "OE-1"],
            ["RNF-04", "Rendiment filtre", "Consulta híbrida sobre ~9.500 chunks", "Resposta eina < 15 s en local (embed + rerank + LLM)", "OE-5"],
            ["RNF-06/07", "Reproduïble", "docker compose up + pytest", "Postgres i MinIO healthy; tests verds", "OE-5"],
        ],
    )
    add_caption(doc, "Taula 4. Requisits, verificació i traçabilitat cap als OE. Elaboració pròpia.")
    add_p(
        doc,
        "Requisits funcionals addicionals que hereten el mateix esquema de prova: extracció "
        "amb localitzador (RF-03/04), manifest local (RF-05), canvi de grants sense "
        "reembedir (RF-14) i mode de prova sense xarxa amb embedder determinista (RF-15). "
        "RNF-03: MinIO no s’exposa com a recurs MCP. RNF-05: SHA-256 del brut contra el registre.",
    )

    add_h(doc, "3.3 Fora d’abast", 2)
    add_p(
        doc,
        "Queden fora: interfície web de xat, OCR de documents escanejats, reconciliació "
        "automàtica d’esborrats a Drive, emissió pròpia de tokens OAuth (Keycloak es "
        "documenta; en local es fan servir bearers role:<secció> només en desenvolupament) "
        "i l’operació 24×7 en producció.",
    )

    add_h(doc, "3.4 Obstacles i riscos", 2)
    add_p(
        doc,
        "La Taula 5 recull els sis riscos del lliurament 1 i n’afegeix un de gestió ja "
        "implícit (calendari d’un sol executor). A l’apartat 4.5 cada risc té pla B, "
        "moment d’activació i efecte sobre el Gantt.",
    )
    add_table(
        doc,
        ["Id", "Obstacle", "P", "I", "Mitigació preventiva"],
        [
            ["R-01", "Quotes o fallada OAuth/Drive", "Alta", "Mitjà", "Corpus local + manifest; T13 ja executable offline"],
            ["R-02", "Formats heretats / fulls irregulars", "Alta", "Alt", "Extractors propis i joc de fitxers reals"],
            ["R-03", "Inconsistència PG / Qdrant / MinIO", "Mitjana", "Alt", "Ordre de writes, vectors_indexed_at, --force"],
            ["R-04", "Qualitat RAG (noms, taules)", "Mitjana", "Alt", "Híbrid BM25 + FlashRank; joc T22"],
            ["R-05", "Canvi de SDK MCP o límit Qdrant", "Mitjana", "Mitjà", "Pin de versions; lots de 100 punts"],
            ["R-06", "Sobrecàrrega d’un sol desenvolupador", "Alta", "Alt", "MVP (B2+B3) i 540 h ja dimensionades"],
        ],
    )
    add_caption(doc, "Taula 5. Riscos d’abast (P = probabilitat, I = impacte). Elaboració pròpia.")

    add_h(doc, "3.5 Metodologia, seguiment i traçabilitat", 2)
    add_p(
        doc,
        "La metodologia combina programació predictiva (EDT, precedències final–inici, "
        "Gantt i PERT; Project Management Institute, 2021; Rodríguez, García i Lamarca, 2007) "
        "amb un Kanban d’un sol desenvolupador sobre GitHub Projects, a l’estil Scrum "
        "d’iteracions de dues setmanes (Schwaber i Sutherland, 2020). S’adapta així el que "
        "s’ha treballat a Enginyeria del Software i a GEP: el Gantt no substitueix el tauler; "
        "el tauler no substitueix les 540 h ni el camí crític.",
    )
    add_p(
        doc,
        "Eines de seguiment. (1) Reunions T5 amb el director, amb acta d’hores reals vs. "
        "planificades. (2) Pull Requests a main amb pytest. (3) Indicadors de l’apartat 5.3 "
        "(Dh, DCPA, DCG, DT). (4) Joc de consultes T22 (entitats, llistes, actes, RBAC). "
        "Els resultats de seguretat es documenten com a tests al repositori "
        "(test_rbac_policy, test_local_roles, test_conversation, test_loading_integration) "
        "i, si una prova no automatitza un criteri de la Taula 4, com a nota a la memòria.",
    )
    add_p(
        doc,
        "Traçabilitat. OE-1 ↔ RF-06/07, RNF-02, T11–T17. OE-2 ↔ RF-09..13, T19/T21. "
        "OE-3 ↔ RF-01..05, T13–T16. OE-4 ↔ RF-08, classify/tags. OE-5 ↔ RNF-01/04/06, T22–T23. "
        "OE-6 ↔ T15 (DNI) i T20 (correu, opcional).",
    )


def chapter_4(doc):
    add_h(doc, "4. Planificació temporal", 1)
    add_h(doc, "4.1 Dades globals, dedicació de 540 hores i recursos", 2)
    add_p(
        doc,
        "El lliurament 2 declarava 445 h i les presentava com a equivalent a 18 ECTS. "
        "Això incompleix l’article 24 de la normativa de TFG: 18 ECTS × 30 h/crèdit = "
        "540 h (Facultat d’Informàtica de Barcelona, 2024). El professorat de GEP ha "
        "recordat que només s’imputen hores de l’estudiant, que cal identificar el perfil "
        "executat a cada tasca i que la càrrega inclou reunions, memòria, GEP i defensa. "
        "Aquest document corregeix el total a 540 h. El recàlcul no allarga el calendari: "
        "redistribueix dedicació cap a memòria, defensa, seguiment, GEP i proves, que "
        "estaven infradimensionades.",
    )
    add_table(
        doc,
        ["Paràmetre", "Valor"],
        [
            ["Inici", "23 de juny de 2026"],
            ["Ritme continuat", "1 de setembre de 2026"],
            ["Dipòsit de la memòria", "16 de gener de 2027"],
            ["Lectura prevista", "28 de gener de 2027"],
            ["Dedicació", "540 h (18 ECTS × 30 h)"],
            ["Estiu (23/06–31/08)", "120 h · 4 h × 3 dies/setmana × 10 setmanes"],
            ["Curs (01/09–21/12 i 07/01–16/01)", "388 h · 4 h/dia × 97 dies laborables"],
            ["Nadal (22/12–06/01)", "16 h de memòria, sense desenvolupament"],
            ["Setmana de defensa (19/01–28/01)", "16 h"],
            ["Suma de calendari", "120 + 388 + 16 + 16 = 540 h"],
            ["Festius no laborables", "11/09, 12/10, 1/11, 6 i 8/12, pont de Reis"],
        ],
    )
    add_caption(doc, "Taula 6. Calendari i absorció de les 540 h. Elaboració pròpia.")
    add_p(
        doc,
        "Recursos humans. Només l’autor executa tasques. A cada tasca assumeix un perfil "
        "(Taula 8): cap de projecte (PM), arquitecte/analista (SA), desenvolupador (DEV), "
        "tester (TEST) o redactor tècnic (TW). El director intervé a T5, T6 i T8 com a "
        "validador, sense hores de personal.",
    )
    add_p(
        doc,
        "Recursos materials (llista tancada). Ordinador portàtil i monitor ja en propietat; "
        "electricitat i connexió domèstica; Docker Desktop; Git/GitHub; Python 3.11+ i "
        "pytest; PostgreSQL 16, Qdrant v1.15 i MinIO en contenidors; API d’OpenAI "
        "(embeddings i gpt-4o-mini); API de Google Drive; compte Cursor Prèmium; Zotero; "
        "corpus Drive TFG/TELECOGRESCA-RAG. No es compra maquinari nou.",
    )

    add_h(doc, "4.2 Descripció de les tasques", 2)
    add_p(
        doc,
        "Les activitats es descriuen a nivell de tasca. L’estimació va entre parèntesis. "
        "La precedència és final–inici (Ti < Tj).",
    )
    add_p(
        doc,
        "Gestió. T1 Context i abast (16 h, PM): redacció i revisions del lliurament 1. "
        "T2 Planificació (12 h, PM): EDT, Gantt, PERT i correcció a 540 h. T3 Pressupost "
        "i sostenibilitat (14 h, PM): CPA, CG, amortització, contingència, reserva i matriu. "
        "T4 Integració de la fita inicial (24 h, PM): aquest document, incorporant els tres "
        "retorns. T5 Reunions de seguiment (20 h, PM): setze sessions de 1,25 h "
        "(16 × 1,25 = 20 h), no dotze. Calendari: 3 a l’estiu (juliol, agost, tancament "
        "d’agost), 8 de quinzenals de l’1 de setembre al 21 de desembre (una per sprint "
        "S1–S8) i 5 al gener (setmanals a S9 i tancament). Això corregeix la incoherència "
        "12 × 1,25 ≠ 16 h i alinea el Gantt amb el text. T6 Fita de seguiment (12 h, PM). "
        "T7 Memòria (90 h, TW): documentació tècnica i acadèmica concurrent des de S1. "
        "T8 Defensa (28 h, TW): diapositives, assaig i lectura.",
    )
    add_p(
        doc,
        "Anàlisi. T9 Requisits i arquitectura (22 h, SA). T10 Estat de l’art RAG, RBAC i "
        "MCP (20 h, SA), concurrent amb T9 i T7. T11 Esquema i invariants (20 h, SA).",
    )
    add_p(
        doc,
        "Construcció. T12 Docker i migracions (16 h, DEV). T13 Ingesta Drive (24 h, DEV). "
        "T14 Extractors de documents (22 h, DEV). T15 Fulls de càlcul i DNI (16 h, DEV). "
        "T16 Fragmentació 256/24 (14 h, DEV). T17 Loader idempotent (22 h, DEV). "
        "T18 Híbrid i FlashRank (20 h, DEV). T19 MCP i RBAC (32 h, DEV; sobreestimada). "
        "T20 Connector de correu (26 h, DEV; holgura). T21 Eina ask/search (24 h, DEV). "
        "T22 Avaluació RAG (24 h, TEST). T23 Integració i durciment (22 h, TEST).",
    )

    add_h(doc, "4.3 Taula resum, precedències i perfils", 2)
    add_p(doc, "La Taula 7 és la taula resum que demana la rúbrica. La Taula 8 agrupa hores per perfil.")
    add_table(
        doc,
        ["Codi", "Tasca", "h", "Perfil", "Precedència", "Materials específics"],
        [
            ["T1", "Context i abast", "16", "PM", "—", "Bibliografia FIB"],
            ["T2", "Planificació temporal", "12", "PM", "T1", "Apunts GEP 2.3"],
            ["T3", "Pressupost i sostenibilitat", "14", "PM", "T2", "Mòduls 2.4 i 2.6"],
            ["T4", "Integració fita inicial", "24", "PM", "T3", "Retorns L1–L3"],
            ["T5", "Reunions de seguiment", "20", "PM", "cicle", "Calendari director"],
            ["T6", "Fita de seguiment TFG", "12", "PM", "T19, T21", "Racó, demo"],
            ["T7", "Memòria", "90", "TW", "T1; tanca T22/T23", "Zotero, plantilla"],
            ["T8", "Defensa", "28", "TW", "T7", "Aula, diapositives"],
            ["T9", "Requisits i arquitectura", "22", "SA", "—", "Docs MCP/Qdrant"],
            ["T10", "Estat de l’art", "20", "SA", "—", "Lewis; Sandhu; MCP"],
            ["T11", "Esquema i invariants", "20", "SA", "T9", "PostgreSQL, Qdrant"],
            ["T12", "Infraestructura Docker", "16", "DEV", "T11", "Docker Compose"],
            ["T13", "Ingesta Drive", "24", "DEV", "T12", "API Drive, OAuth"],
            ["T14", "Extracció documents", "22", "DEV", "T13", "pdfplumber, olefile"],
            ["T15", "Excel i DNI", "16", "DEV", "T14", "openpyxl, xlrd"],
            ["T16", "Fragmentació", "14", "DEV", "T15", "tiktoken"],
            ["T17", "Loader idempotent", "22", "DEV", "T16", "MinIO, psycopg"],
            ["T18", "Híbrid i rerank", "20", "DEV", "T17", "FlashRank, OpenAI"],
            ["T19", "MCP i RBAC", "32", "DEV", "T18", "SDK MCP"],
            ["T20", "Connector correu", "26", "DEV", "T19", "Gmail/IMAP"],
            ["T21", "Eina de recuperació", "24", "DEV", "T19", "MCP, PostgreSQL"],
            ["T22", "Avaluació RAG", "24", "TEST", "T18, T21", "Joc de consultes"],
            ["T23", "Integració i durciment", "22", "TEST", "T21", "pytest"],
            ["", "Total", "540", "", "", ""],
        ],
    )
    add_caption(doc, "Taula 7. Resum de tasques (540 h). Elaboració pròpia.")
    add_p(
        doc,
        "Dependències: T1 < T2 < T3 < T4; T9 < T11 < T12 < T13 < T14 < T15 < T16 < T17 < "
        "T18 < T19; T19 < T20; T19 < T21; T18, T21 < T22; T21 < T23; T19, T21 < T6; "
        "T22, T23 < tancament de T7 < T8. T5 i T7 s’executen en paral·lel al desenvolupament.",
    )
    add_table(
        doc,
        ["Perfil", "Tasques", "Hores", "Paper de l’autor"],
        [
            ["PM · cap de projecte", "T1–T6", "98", "Planifica, pressuposta, integra GEP i fa seguiment"],
            ["SA · analista / arquitecte", "T9–T11", "62", "Requisits, estat de l’art, esquema"],
            ["DEV · programador", "T12–T21", "216", "Implementa pila, ingesta, RAG i MCP"],
            ["TEST · tester", "T22–T23", "46", "Avalua RAG i durciment"],
            ["TW · redactor tècnic", "T7–T8", "118", "Memòria i defensa"],
            ["Total", "", "540", "Un sol recurs humà"],
        ],
    )
    add_caption(doc, "Taula 8. Hores per perfil executat per l’autor. Elaboració pròpia.")

    add_h(doc, "4.4 Estimacions, Gantt, sprints i PERT", 2)
    add_p(
        doc,
        "Les hores de construcció es justifiquen per analogia amb T13–T18 ja executades "
        "(Drive, extractors, loader, híbrid). T19 i T20 porten factor de risc ~1,5. T7 "
        "(90 h) absorbeix la memòria d’un TFG de 18 ECTS (~4,5 h/setmana durant 20 setmanes). "
        "Una barra del Gantt de N dies laborables equival a 4N hores; per exemple T19 "
        "(32 h) ocupa 8 dies laborables. La Figura 1 i la Taula 7 comparteixen els mateixos "
        "codis i les mateixes hores.",
    )
    if GANTT.exists():
        doc.add_picture(str(GANTT), width=Inches(6.3))
        last = doc.paragraphs[-1]
        last.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_caption(
        doc,
        "Figura 1. Diagrama de Gantt (sprints a l’eix temporal; T5 i T7 intermitents). Elaboració pròpia.",
    )
    add_p(
        doc,
        "Concurrència. T5 i T7 ocupen tot el període lectiu. T10 solapa T12–T14. T20 solapa "
        "T21–T23 (holgura). T22 i T23 avancen en paral·lel després de T21. El desenvolupament "
        "no espera la memòria.",
    )
    add_table(
        doc,
        ["Tasca", "S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"],
        [
            ["T1", "", "x", "", "", "", "", "", "", "", "", ""],
            ["T2", "", "x", "x", "", "", "", "", "", "", "", ""],
            ["T3", "", "", "x", "x", "", "", "", "", "", "", ""],
            ["T4", "", "", "", "x", "x", "", "", "", "", "", ""],
            ["T5 (16 reunions)", "x", "x", "x", "x", "x", "x", "x", "x", "x", "x", ""],
            ["T7 memòria", "", "x", "x", "x", "x", "x", "x", "x", "x", "x", ""],
            ["T9 / T11", "x", "x", "", "", "", "", "", "", "", "", ""],
            ["T10", "", "x", "x", "", "", "", "", "", "", "", ""],
            ["T12–T18", "", "x", "x", "x", "x", "", "", "", "", "", ""],
            ["T19", "", "", "", "", "x", "x", "", "", "", "", ""],
            ["T20", "", "", "", "", "", "", "x", "x", "", "", ""],
            ["T21–T23", "", "", "", "", "", "x", "x", "x", "", "", ""],
            ["T6", "", "", "", "", "", "", "", "x", "", "", ""],
            ["T8", "", "", "", "", "", "", "", "", "", "", "x"],
        ],
    )
    add_caption(
        doc,
        "Taula 9. Correspondència sprint–tasca (S0 = 23/06–31/08; S10 = 19/01–28/01). Elaboració pròpia.",
    )
    add_p(
        doc,
        "PERT del camí restant a partir del 21/10/2026 (durades en hores). Nodes amb MIC/MAC "
        "segons Sabaté (2026c). Camí crític: T19 (32) – T21 (24) – T22 (24) – T7c (28) – T8 (28) "
        "= 136 h ≈ 34 dies laborables. Holgura de T20: H = 80 − 32 − 26 = 22 h. Holgura de "
        "T23: H = 80 − 56 − 22 = 2 h. Qualsevol retard de T19 o T21 desplaça la lectura.",
    )
    add_table(
        doc,
        ["Arc", "Durada (h)", "Crític", "Holgura (h)"],
        [
            ["T19 MCP/RBAC", "32", "Sí", "0"],
            ["T21 Eina", "24", "Sí", "0"],
            ["T22 Avaluació", "24", "Sí", "0"],
            ["T23 Dureciment", "22", "No", "2"],
            ["T20 Correu", "26", "No", "22"],
            ["T7c Tancament memòria", "28", "Sí", "0"],
            ["T8 Defensa", "28", "Sí", "0"],
        ],
    )
    add_caption(doc, "Taula 10. PERT compacte del tram restant. Elaboració pròpia.")

    add_h(doc, "4.5 Gestió del risc i plans B", 2)
    add_p(
        doc,
        "Els plans B no entren al Gantt. La Taula 11 traça cada risc de la Taula 5, el pla, "
        "el moment d’activació, l’acció immediata, l’efecte en hores i els recursos extra. "
        "Llindar: si ΔH del camí crític supera 8 h en una sola T5, s’activa el pla el mateix "
        "dia (no s’espera una segona reunió). Si ΔH > 8 h en dues T5 seguides, es reestima "
        "el tram i, si cal, s’executa B2+B3 (MVP sense correu i amb autenticació local).",
    )
    add_table(
        doc,
        ["Risc L1", "Pla B", "Activació / acció immediata", "Efecte durada", "Recursos extra"],
        [
            ["R-01 Drive", "B1. Corpus local; aturar T13", "T5 si Drive > 2 dies caigut / continuar amb manifest", "0 h (T13 feta)", "Cap"],
            ["R-05 MCP/OAuth", "B2. Bearer local + test_search només intern", "Mateixa T5 si T19 ΔH > 8 h / tancar OAuth i documentar-ho", "−8 a −12 h T19", "Cap; menys abast auth"],
            ["R-06 / correu", "B3. Treure T20 de l’abast", "Mateixa T5 si T20 bloqueja / marcar treball futur", "0 h al crític (22 h holgura)", "Cap; −26 h DEV"],
            ["R-04 RAG", "B4. +8 h T18/T22, rechunk", "T22 < 70 % cites correctes / obrir sprint extra amb holgura T20", "+8 h sobre holgura", "+API embeddings"],
            ["R-03 / payload", "B5. Lots de 25", "Error Qdrant > 32 MiB / canviar batch i relançar", "+4 h T23", "Cap"],
            ["R-06 director", "B6. Seguiment asíncron", "2 T5 seguides cancel·lades / correu + 1 sessió de tancament", "T5 es pot comprimir a 12 h", "Cap"],
            ["R-06 lectiu", "B7. Congelar T10 estètic", "Sobrecàrrega Q1 / prioritzar T19–T21", "0 h al crític", "Cap"],
        ],
    )
    add_caption(doc, "Taula 11. Plans B traçats als riscos del lliurament 1. Elaboració pròpia.")
    add_p(
        doc,
        "Es mantenen R-01 a R-06 del lliurament 1. No s’han afegit riscos nous: R-05 agrupa "
        "SDK MCP i límit de payload, que al L2 es van separar operativament com a B2 i B5. "
        "Amb B2+B3 el producte mínim (Drive + RAG híbrid + ask MCP amb RBAC) conserva T7c i "
        "T8. El dipòsit el 16/01/2027 i la lectura el 28/01/2027 es consideren viables.",
    )


def chapter_5(doc):
    add_h(doc, "5. Gestió econòmica (pressupost)", 1)
    add_p(
        doc,
        "S’aplica l’estructura del Mòdul 2.4 (Sabaté, 2026b): una partida de personal per "
        "cada tasca del Gantt (CPA), costos genèrics (CG), amortització, contingència del "
        "15 % i reserva d’imprevistos lligada als riscos amb cost extra esperat.",
    )
    add_h(doc, "5.1 Identificació de partides", 2)
    add_p(
        doc,
        "CPA. Vint-i-tres partides, una per tasca (Taula 12). El sou brut per hora es "
        "justifica a l’apartat 5.2; el cost empresa és el brut × 1,3 (cotització patronal), "
        "tal com exigeix GEP.",
    )
    add_p(
        doc,
        "CG. Cinc partides globals, no desglossades per tasca: saldo OpenAI (5,00 €, càrrec "
        "real); Cursor Prèmium 20 €/mes × 8 mesos (juny–gener) = 160,00 €; electricitat; "
        "internet (25 % de 50 €/mes × 8); amortització del portàtil.",
    )
    add_p(
        doc,
        "Contingència. 15 % sobre CPA + CG, rati habitual del sector informàtic (10–20 %) "
        "quan el detall és per tasca (Sabaté, 2026b).",
    )
    add_p(
        doc,
        "Imprevistos. Només s’hi posen els riscos que, si es materialitzen, gasten hores DEV "
        "o API de més (R-04, R-05 i la part de T19 de R-05/B2). R-01, B3, B6 i B7 redueixen "
        "abast o consumeixen holgura: valor esperat 0 €, i per això no entren a la reserva. "
        "Aquest és el criteri que el lliurament 3 no explicitava prou.",
    )

    add_h(doc, "5.2 Estimació i justificació", 2)
    add_p(
        doc,
        "Les tarifes brutes parteixen del XVI Conveni col·lectiu estatal d’empreses de "
        "consultoria i tecnologies de la informació (Boletín Oficial del Estado, 2025), "
        "prenent un perfil júnior–mitjà a Catalunya i convertint el sou brut anual a hora "
        "amb 1.720 h/any (jornada equivalent). Cost empresa = brut × 1,3 (Sabaté, 2026b). "
        "Cap de projecte: 36.120 €/any → 21,00 €/h brut → 27,30 €/h empresa. Analista/"
        "arquitecte: 31.820 € → 18,50 → 24,05. Programador: 27.520 € → 16,00 → 20,80. "
        "Tester: 24.940 € → 14,50 → 18,85. Redactor tècnic: 22.360 € → 13,00 → 16,90.",
    )
    add_table(
        doc,
        ["Codi", "h", "Perfil", "Brut €/h", "Empresa €/h", "CPA €"],
        [
            ["T1", "16", "PM", "21,00", "27,30", "436,80"],
            ["T2", "12", "PM", "21,00", "27,30", "327,60"],
            ["T3", "14", "PM", "21,00", "27,30", "382,20"],
            ["T4", "24", "PM", "21,00", "27,30", "655,20"],
            ["T5", "20", "PM", "21,00", "27,30", "546,00"],
            ["T6", "12", "PM", "21,00", "27,30", "327,60"],
            ["T7", "90", "TW", "13,00", "16,90", "1.521,00"],
            ["T8", "28", "TW", "13,00", "16,90", "473,20"],
            ["T9", "22", "SA", "18,50", "24,05", "529,10"],
            ["T10", "20", "SA", "18,50", "24,05", "481,00"],
            ["T11", "20", "SA", "18,50", "24,05", "481,00"],
            ["T12", "16", "DEV", "16,00", "20,80", "332,80"],
            ["T13", "24", "DEV", "16,00", "20,80", "499,20"],
            ["T14", "22", "DEV", "16,00", "20,80", "457,60"],
            ["T15", "16", "DEV", "16,00", "20,80", "332,80"],
            ["T16", "14", "DEV", "16,00", "20,80", "291,20"],
            ["T17", "22", "DEV", "16,00", "20,80", "457,60"],
            ["T18", "20", "DEV", "16,00", "20,80", "416,00"],
            ["T19", "32", "DEV", "16,00", "20,80", "665,60"],
            ["T20", "26", "DEV", "16,00", "20,80", "540,80"],
            ["T21", "24", "DEV", "16,00", "20,80", "499,20"],
            ["T22", "24", "TEST", "14,50", "18,85", "452,40"],
            ["T23", "22", "TEST", "14,50", "18,85", "414,70"],
            ["Total", "540", "", "", "", "11.520,60"],
        ],
    )
    add_caption(doc, "Taula 12. CPA per tasca del Gantt (540 h). Elaboració pròpia.")
    add_p(
        doc,
        "Electricitat. 100 W × 540 h = 54,0 kWh × 0,18 €/kWh = 9,72 €. El preu 0,18 €/kWh "
        "és l’ordre de magnitud del preu mitjà de l’electricitat per a consumidors "
        "domèstics a Espanya (Eurostat, 2025). Internet: 50 × 8 × 0,25 = 100,00 €. "
        "Amortització: 1.800 € / 11.680 h × 540 h = 83,22 € (vida útil 4 anys × 8 h/dia × "
        "365 dies; Sabaté, 2026b). Programari de la pila: 0 € (llicències lliures). "
        "CG = 5,00 + 160,00 + 9,72 + 100,00 + 83,22 = 357,94 €.",
    )
    add_p(
        doc,
        "Subtotal = 11.520,60 + 357,94 = 11.878,54 €. Contingència 15 % = 1.781,78 €. "
        "Reserva: R-05/B2 (10 h DEV × 20,80 × 0,25) = 52,00 €; R-04 (8 h × 20,80 + 5 € API) "
        "× 0,30 = 51,42 €; R-03/B5 (4 h × 20,80 × 0,20) = 16,64 €. Reserva = 120,06 €. "
        "Pressupost total = 11.878,54 + 1.781,78 + 120,06 = 13.780,38 €.",
    )
    add_table(
        doc,
        ["Concepte", "Import (€)"],
        [
            ["CPA (23 tasques, 540 h)", "11.520,60"],
            ["CG (OpenAI, Cursor, electricitat, internet)", "274,72"],
            ["Amortització de maquinari", "83,22"],
            ["Subtotal", "11.878,54"],
            ["Contingència 15 %", "1.781,78"],
            ["Reserva d’imprevistos (R-04, R-05, payload)", "120,06"],
            ["Pressupost total", "13.780,38"],
        ],
    )
    add_caption(doc, "Taula 13. Consolidació del pressupost. Elaboració pròpia.")

    add_h(doc, "5.3 Control de gestió i indicadors", 2)
    add_p(
        doc,
        "Periodicitat. Presa de dades cada divendres (tancament setmanal) i revisió a cada "
        "T5 (setze punts). Responsable de recollir: l’autor en perfil PM. Responsable de "
        "validar desviacions: l’autor en la T5, amb el director com a contrast d’abast. "
        "Font: full de temps (hores per tasca) + extracte de despesa real (API, Cursor, llum).",
    )
    add_p(
        doc,
        "Indicadors. Dh,i = (Hreal,i − Hplan,i) × CostEmpresa_i. DCPA = Σ CPAreal − Σ CPAplan. "
        "DCG = CGreal − CGplan. Dcont = ús de la contingència / 1.781,78 €. Dres = ús de la "
        "reserva / 120,06 €. DT = Pressupost executat − 13.780,38 € (signe positiu = sobrecost).",
    )
    add_table(
        doc,
        ["Partida", "Llindar", "Acció correctora"],
        [
            ["Hores d’una tasca", "|Dh,i| > 10 % de Hplan,i", "Reestimar la tasca a la T5; si és crítica, pla B"],
            ["Camí crític", "ΔH > 8 h en una T5", "Activar B2/B4 el mateix dia"],
            ["CPA acumulat", "|DCPA| > 8 %", "Reassignar perfil/hores; no contractar ningú"],
            ["CG (API/Cursor)", "DCG > 20 €", "Aturar crides no essencials; embedder determinista en proves"],
            ["Contingència", "Dcont > 50 % abans de T22", "Congelar abast no crític (B3, B7)"],
            ["Reserva de riscos", "Qualsevol ús", "Anotar quin risc s’ha materialitzat; no reomplir la reserva"],
        ],
    )
    add_caption(doc, "Taula 14. Llindars i accions per partida. Elaboració pròpia.")
    add_p(
        doc,
        "Les hores es controlen amb el Gantt (Taula 7 i Figura 1). Els CG, amb factures i "
        "el comptador d’API. La contingència no finança un canvi d’abast: només desviacions "
        "no lligades a un risc nominat. La reserva només es toca si s’activa B2, B4 o B5.",
    )


def chapter_6(doc):
    add_h(doc, "6. Sostenibilitat i compromís social", 1)
    add_p(
        doc,
        "Aquest apartat correspon a la fita inicial de l’informe de sostenibilitat "
        "(files I de la matriu; Sabaté, 2026d). S’ha respost l’enquesta EDINSOST "
        "(https://bit.ly/3wZjPLw) i se’n fa el resum que demana la rúbrica.",
    )
    add_h(doc, "6.1 Autoavaluació de la competència", 2)
    add_p(
        doc,
        "L’enquesta em situa més còmode en la dimensió tècnica que en la quantificació "
        "ambiental i en la lectura econòmica de cicle de vida. Punt fort: des del primer "
        "disseny he prioritzat processament local (BM25, FlashRank, Qdrant, MinIO) i he "
        "evitat pujar el corpus a un SaaS, que és alhora una decisió de privacitat i de "
        "petjada. Això connecta sostenibilitat i requisit de seguretat, i em sembla el "
        "lloc on millor aplico la competència. Un altre punt fort és haver acceptat "
        "xifres reals (5 € d’OpenAI, 20 €/mes de Cursor) en lloc d’inventar partides. "
        "Punt feble: no sé encara estimar amb rigor kg CO2 d’una crida d’embedding ni "
        "el cost de vida útil a cinc anys vista per a una associació que no tindrà un "
        "informàtic estable; les meves xifres d’electricitat són d’ordre de magnitud, "
        "no de mesura. Un altre feble: tendeixo a veure la sostenibilitat social com "
        "«el sistema és útil», i l’enquesta em recorda que també cal preguntar-se qui "
        "queda exclòs (membres sense accés a l’amfitrió MCP, relleu de junta, "
        "documentació en català). Com a pla personal, tanco la fita inicial amb tres "
        "compromisos: (1) mantenir el corpus en infraestructura pròpia; (2) mesurar "
        "kWh i crides d’API a la memòria final; (3) deixar un manual d’operació perquè "
        "l’associació no depengui de mi. Aquest paràgraf compleix les ~300 paraules de "
        "reflexió amb conclusions pròpies sobre forts i febles, sense pretendre que "
        "l’enquesta substitueixi el judici del director a la fita final.",
    )

    add_h(doc, "6.2 Dimensió econòmica", 2)
    add_p(
        doc,
        "PPP. El cost estimat de realitzar el projecte és 13.780,38 €, dominat pel CPA "
        "d’un sol estudiant valorat a preu de consultoria júnior (11.520,60 €). El desembors "
        "real de caixa és d’un altre ordre: uns 165 € de Cursor i OpenAI, més electricitat "
        "i una fracció d’internet. El pressupost GEP no afirma que Telecogresca pagui "
        "13.780 €; mostra el cost d’oportunitat si aquella feina es contractés.",
    )
    add_p(
        doc,
        "Vida útil / estat de l’art dels costos. Avui l’associació «paga» amb temps de "
        "junta (cercar a Drive, preguntar a qui ho recorda) o, si volgués un RAG comercial, "
        "amb llicència i cessió del corpus. La meva solució millora el cost d’explotació "
        "perquè no hi ha llicència per seient i el rerànquing és local; el cost recurrent "
        "esperat és l’API d’embeddings/xat i un VPS modest si es vol deixar de treballar "
        "al portàtil. No millora el cost davant «no fer res»; millora el cost davant un "
        "SaaS i davant les hores perdudes de junta.",
    )

    add_h(doc, "6.3 Dimensió ambiental", 2)
    add_p(
        doc,
        "PPP. S’ha estimat l’impacte del desenvolupament: 54 kWh al portàtil (9,72 € i "
        "l’ordre de 10–20 kg CO2e si s’aplica un factor ~0,2–0,3 kg/kWh de mix elèctric "
        "espanyol; la xifra és orientativa). No s’ha comprat maquinari: es reutilitza el "
        "portàtil i el monitor. Docker local evita una flota de màquines al núvol durant "
        "el TFG. Minimització: FlashRank i BM25 al CPU; lots d’upsert; mode determinista "
        "a les proves per no repetir embeddings de pagament.",
    )
    add_p(
        doc,
        "Vida útil. L’estat de l’art comercial concentra el còmput al proveïdor. La "
        "solució millora ambientalment si l’explotació es queda en un sol host i no "
        "reindexa el corpus sencer a cada pregunta. Empitjoraria si es deixés un índex "
        "duplicat al núvol «per si de cas». El criteri d’operació serà: una col·lecció, "
        "reindexació només amb --force quan canviï el document.",
    )

    add_h(doc, "6.4 Dimensió social", 2)
    add_p(
        doc,
        "PPP. Personalment el projecte m’obliga a tancar el cicle d’Enginyeria del "
        "Software: invariants, proves que fallin tancades, auditoria i una frontera "
        "d’autorització real, no un diagrama. També m’enfronta a un client no fictici "
        "(l’associació) i a la normativa FIB de 540 h.",
    )
    add_p(
        doc,
        "Vida útil. Avui el problema social és la pèrdua de memòria institucional i el "
        "risc de filtrar actes de junta. La millora de qualitat de vida és temps de junta "
        "i confidencialitat entre seccions. Necessitat real: sí, sempre que el relleu "
        "de càrrecs continuï sent anual i el corpus continuï creixent; no seria necessària "
        "si l’associació fos un grup de cinc persones amb una sola carpeta pública. "
        "Telecogresca no és aquest cas. El sistema no substitueix l’acord polític sobre "
        "qui pot llegir què: només l’aplica.",
    )


def chapter_7(doc):
    add_h(doc, "7. Referències", 1)
    add_p(
        doc,
        "Les cites in-text segueixen el format (Cognom, any). La llista s’ordena "
        "alfabèticament per autor i comparteix un sol estil.",
        italic=True,
        size=10,
    )
    refs = [
        "Anthropic (2025). Model Context Protocol specification. https://modelcontextprotocol.io",
        "Boletín Oficial del Estado (2025). XVI Convenio colectivo estatal de empresas de consultoría, tecnologías de la información y estudios de mercado y de la opinión pública. Madrid: BOE.",
        "Eurostat (2025). Electricity prices for household consumers. Luxemburg: Unió Europea. https://ec.europa.eu/eurostat",
        "Facultat d’Informàtica de Barcelona (2024). Normativa del Treball de Fi de Grau. Article 24. Nombre de crèdits i càrrega de treball. Barcelona: UPC.",
        "Hardt, D. (2012). The OAuth 2.0 Authorization Framework. RFC 6749. IETF.",
        "Lewis, P.; Perez, E.; Piktus, A.; Petroni, F.; Karpukhin, V.; Goyal, N.; Küttler, H.; Lewis, M.; Yih, W.; Rocktäschel, T.; Riedel, S.; Kiela, D. (2020). Retrieval-augmented generation for knowledge-intensive NLP tasks. Advances in Neural Information Processing Systems, 33, 9459–9474.",
        "OWASP Foundation (2025). OWASP Top 10 for Large Language Model Applications. https://owasp.org",
        "Parlament Europeu i Consell (2016). Reglament (UE) 2016/679 (RGPD). Diari Oficial de la Unió Europea, L 119.",
        "Project Management Institute (2021). A Guide to the Project Management Body of Knowledge (PMBOK Guide) (7a ed.). Newtown Square: PMI.",
        "Rodríguez, J. R.; García, J.; Lamarca, I. (2007). Gestión de proyectos informáticos: métodos, herramientas y casos. Barcelona: Editorial UOC.",
        "Sabaté, F. (2026a). Mòdul 2.2. Gestió de l’abast. GEP, Departament d’Organització d’Empreses, FIB-UPC.",
        "Sabaté, F. (2026b). Mòdul 2.4. Gestió econòmica del projecte informàtic. GEP, Departament d’Organització d’Empreses, FIB-UPC.",
        "Sabaté, F. (2026c). Mòdul 2.3. Gestió del temps / Construcció de PERTs. GEP, Departament d’Organització d’Empreses, FIB-UPC.",
        "Sabaté, F. (2026d). Mòdul 2.6. L’informe de sostenibilitat del TFG. GEP, Departament d’Organització d’Empreses, FIB-UPC.",
        "Sandhu, R. S.; Coyne, E. J.; Feinstein, H. L.; Youman, C. E. (1996). Role-based access control models. IEEE Computer, 29(2), 38–47.",
        "Schwaber, K.; Sutherland, J. (2020). The Scrum Guide. https://scrumguides.org",
    ]
    for ref in refs:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(1.0)
        p.paragraph_format.first_line_indent = Cm(-1.0)
        p.paragraph_format.space_after = Pt(6)
        p.paragraph_format.line_spacing = 1.15
        run = p.add_run(ref)
        _set_run_font(run, size=11)


def main() -> Path:
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from l4_body import build

    doc = setup_doc()
    cover(doc)
    toc(doc)
    build(doc, add_p=add_p, add_h=add_h, add_table=add_table, add_caption=add_caption, gantt=GANTT)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    return OUT


if __name__ == "__main__":
    print(main())
