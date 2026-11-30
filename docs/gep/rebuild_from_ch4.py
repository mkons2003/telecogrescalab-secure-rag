"""Reconstrueix el L4 des del capítol 4 sobre la còpia corregida de l'autor.

No modifica portada, índex ni capítols 1–3. Substitueix des del títol
«4. Metodologia i rigor» fins al final (menys w:sectPr).
"""

from __future__ import annotations

import shutil
import sys
from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches
from docx.text.paragraph import Paragraph

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from generate_l4_docx import (  # noqa: E402
    GANTT,
    add_caption,
    add_h,
    add_p,
    add_table,
)

PERT = ROOT / "figura2_pert.png"
SRC = Path(r"C:\Users\marti\Downloads") / "Còpia de GEP_Lliurament4_Document_final_Marti_Constans.docx"
OUT_DOWNLOADS = SRC
OUT_REPO = ROOT / "GEP_Lliurament4_Document_final_Marti_Constans.docx"
BACKUP = ROOT / "backup_copia_usuari_abans_ch4.docx"


def strip_from_chapter_4(doc: Document) -> None:
    body = doc.element.body
    started = False
    remove = []
    for child in list(body):
        if child.tag == qn("w:sectPr"):
            continue
        if not started and child.tag == qn("w:p"):
            p = Paragraph(child, doc)
            style = p.style.name if p.style else ""
            text = (p.text or "").strip()
            if style.startswith("Heading 1") and text.startswith("4."):
                started = True
        if started:
            remove.append(child)
    for el in remove:
        el.getparent().remove(el)


def write_from_ch4(doc: Document) -> None:
    gantt = GANTT
    pert = PERT

    add_h(doc, "4. Metodologia i rigor", 1)
    add_p(
        doc,
        "Aquest capítol descriu com s’executa el projecte i com es comprova que s’assoleixen "
        "els objectius, en relació amb el que s’ha treballat a Enginyeria del Software i a GEP. "
        "El mètode és el mateix que el del lliurament 2, amb les correccions de càrrega (540 h) "
        "i de ritual de seguiment (setze T5).",
    )

    add_h(doc, "4.1 Metodologia de treball", 2)
    add_p(
        doc,
        "S’adopta una programació predictiva —EDT, precedències final–inici, Gantt i PERT "
        "(Project Management Institute, 2021; Rodríguez, García i Lamarca, 2007; Sabaté, "
        "2026c)— combinada amb un Kanban d’un sol desenvolupador sobre GitHub Projects i "
        "iteracions de dues setmanes a l’estil Scrum (Schwaber i Sutherland, 2020). No hi ha "
        "daily d’equip: l’autor és l’únic executor. Es conserven tres rituals: el sprint de "
        "catorze dies, la T5 amb el director com a review i una retrospectiva breu (què "
        "bloqueja el camí crític).",
    )
    add_p(
        doc,
        "És l’opció 1 de Sabaté (2026c): les tasques són files i els sprints ocupen l’eix "
        "temporal. El Gantt no és seqüencial: la memòria (T7) i el seguiment (T5) s’activen "
        "de manera intermitent en paral·lel al desenvolupament. Aquesta combinació s’escull "
        "perquè el TFG té dates de dipòsit i lectura rígides (16 i 28 de gener de 2027) i, "
        "alhora, un risc tècnic alt a T19–T21. El Gantt dóna la data límit; el Kanban, la "
        "visibilitat setmanal; el sprint, el ritme de la T5. No s’aplica Scrum de llibre: "
        "no hi ha Product Owner ni Scrum Master diferents de l’autor, ni planning poker.",
    )
    add_table(
        doc,
        ["Ritual", "Freqüència", "Què es decideix"],
        [
            ["Sprint", "14 dies (S1–S9)", "Quines tasques T1–T23 entren al Sprint Backlog (Taula 13)."],
            ["T5 amb el director", "16 sessions de 1,25 h", "ΔH del camí crític, demo i, si cal, activació d’un pla B."],
            ["Kanban (GitHub Projects)", "Continu", "Una targeta només passa a Fet si el codi és a main i el pytest de la invariant és verd."],
            ["Definition of Done", "Per increment", "Eina MCP no tancada sense un test de denegació fail-closed."],
        ],
        col_widths=[4.0, 4.5, 7.5],
    )
    add_caption(doc, "Taula 3. Rituals de treball. Elaboració pròpia.")

    add_h(doc, "4.2 Gestió del codi", 2)
    add_p(
        doc,
        "El repositori és telecogrescalab-secure-rag a GitHub. El flux és de branques de "
        "funcionalitat (feature/ingest-xlsx, feature/mcp-rbac, etc.) que s’integren a main "
        "amb Pull Request. No s’empra Gitflow complet: amb un sol desenvolupador, una branca "
        "develop estable afegiria cerimònia sense benefici. Les claus viuen a .env, "
        "gitignorat; .env.example documenta les variables. Docker Compose aixeca PostgreSQL "
        "16, Qdrant v1.15.4 i MinIO. Les versions de dependències es pinnen al "
        "requirements.txt del backend.",
    )
    add_p(
        doc,
        "La documentació de disseny (docs/rag_architecture.md, docs/mcp_architecture.md) es "
        "manté al mateix repositori que el codi. Si canvia una invariant, es canvien el "
        "document i el test a la mateixa PR.",
    )

    add_h(doc, "4.3 Validació, mètriques i documentació de proves", 2)
    add_p(
        doc,
        "Les proves s’executen amb pytest: política RBAC (àmbit i prefiltre), bearers locals, "
        "conversa, classificació d’etiquetes i integració del loader (quan Postgres és "
        "accessible). Un requisit de l’apartat 3.2 és verd si el test corresponent passa; si "
        "no és automatitzable (per exemple el temps < 15 s), es deixa una nota a la memòria "
        "amb la mesura. Un objectiu específic es considera assolit si totes les files de "
        "l’apartat 3.2 que s’hi vinculen són verdes. Si a la fita T6 en queden de grogues, "
        "s’activa el pla B abans de tancar T7.",
    )
    add_table(
        doc,
        ["Mètrica", "On es mesura", "Llindar / acció"],
        [
            ["ΔH = Hreal − Hplan del camí crític", "Cada T5", "> 8 h → pla B el mateix dia"],
            ["% completat de T19 i T21", "Cada T5", "Si s’atura, B2 (bearer local)"],
            ["% del joc T22 amb cita de fitxer correcta", "T22", "< 70 % → B4 (+8 h sobre holgura T20)"],
            ["Dh,i, DCPA, DCG, Dcont, Dres, DT", "Apartat 6.6, cada divendres", "Taula 21"],
        ],
        col_widths=[5.5, 4.0, 6.5],
    )
    add_caption(doc, "Taula 4. Mètriques de seguiment. Elaboració pròpia.")

    # ----- 5. Planificació (L2 corregit a 540 h) -----
    add_h(doc, "5. Planificació temporal", 1)
    add_p(
        doc,
        "Aquest capítol és el lliurament 2 integrat i corregit. El lliurament 2 declarava "
        "445 h com a equivalent a 18 ECTS; l’article 24 de la normativa de TFG de la FIB "
        "fixa 18 ECTS × 30 h = 540 h (Facultat d’Informàtica de Barcelona, 2024). També es "
        "corregeix T5: 16 reunions × 1,25 h = 20 h (abans 12 × 1,25, incoherent amb 16 h i "
        "amb un Gantt sense 16 punts). Els rols s’identifiquen a cada tasca. El Gantt i les "
        "taules comparteixen els mateixos codis. El PERT és visible. Cada risc del lliurament "
        "1 té pla B, moment d’activació i efecte sobre la durada.",
    )

    add_h(doc, "5.1 Dades globals i dedicació de 540 hores", 2)
    add_p(
        doc,
        "El període va del 23 de juny de 2026 al 28 de gener de 2027 (220 dies de calendari). "
        "El ritme continuat comença l’1 de setembre. La memòria es diposita el 16 de gener i "
        "la lectura es preveu el 28 de gener. Una barra del Gantt de N dies laborables "
        "equivale a 4N hores. Els festius 11/09, 12/10, 1/11, 6/12, 8/12 i el pont de Reis "
        "no compten com a laborables.",
    )
    add_table(
        doc,
        ["Paràmetre", "Valor (corregit)"],
        [
            ["Data d’inici", "23 de juny de 2026"],
            ["Inici del ritme continuat", "1 de setembre de 2026"],
            ["Dipòsit de la memòria", "16 de gener de 2027"],
            ["Lectura prevista", "28 de gener de 2027"],
            ["Durada de calendari", "220 dies"],
            ["Dedicació total", "540 h (18 ECTS × 30 h, art. 24 FIB)"],
            ["Estiu 23/06–31/08", "120 h (4 h × 3 dies × 10 setmanes)"],
            ["Curs 01/09–16/01", "388 h (4 h/dia × 97 dies laborables)"],
            ["Nadal 22/12–06/01", "16 h de memòria, sense desenvolupament"],
            ["Setmana de defensa", "16 h"],
            ["Suma", "120 + 388 + 16 + 16 = 540 h"],
            ["Recurs humà", "Un sol estudiant; perfil per tasca (Taula 12)"],
        ],
        col_widths=[5.5, 10.5],
    )
    add_caption(doc, "Taula 5. Calendari i absorció de les 540 h. Elaboració pròpia.")

    add_h(doc, "5.2 Recursos humans i materials", 2)
    add_p(
        doc,
        "Només l’autor executa i només les seves hores entren al Gantt i al CPA. A cada "
        "tasca assumeix un perfil: cap de projecte (PM, T1–T6), arquitecte/analista (SA, "
        "T9–T11), desenvolupador (DEV, T12–T21), tester (TEST, T22–T23) o redactor tècnic "
        "(TW, T7–T8). El director valida a T5, T6 i T8; no suma hores de personal.",
    )
    add_table(
        doc,
        ["Tipus", "Recurs", "Ús al TFG"],
        [
            ["Humà", "Autor (cinc perfils)", "540 h imputades"],
            ["Humà", "Director (Àlex Barceló)", "Valida; 0 h al CPA"],
            ["Maquinari", "Portàtil (1.500 €) i monitor (300 €)", "Ja en propietat; s’amortitza la fracció (Taula 19)"],
            ["Programari", "Docker, PostgreSQL 16, Qdrant v1.15.4, MinIO, Python, pytest, Zotero", "Llicència lliure; 0 €"],
            ["API", "OpenAI text-embedding-3-small i gpt-4o-mini", "Saldo real 5 €"],
            ["API", "Google Drive (compte de l’autor)", "Corpus TFG/TELECOGRESCA-RAG"],
            ["Subscripció", "Cursor Prèmium", "20 €/mes × 8 mesos = 160 €"],
            ["Energia / xarxa", "100 W × 540 h; 25 % de la fibra", "9,72 € i 100 € (Taula 18)"],
        ],
        col_widths=[3.0, 6.5, 6.5],
    )
    add_caption(doc, "Taula 6. Recursos humans i materials. Elaboració pròpia.")

    add_h(doc, "5.3 Descripció de les tasques", 2)
    add_p(
        doc,
        "Les activitats es descriuen a nivell de tasca, no de fase, com exigia el retorn "
        "del lliurament 2. Cada subapartat indica hores, perfil, precedència final–inici, "
        "materials i resultat. Les tasques ja executades (T1–T4 i T9–T18 en gran part) es "
        "descriuen en passat; la resta, en futur. L’EDT agrupa les 23 tasques en quatre "
        "paquets que sumen 540 h.",
    )
    add_table(
        doc,
        ["Paquet EDT", "Tasques", "Hores", "%"],
        [
            ["Gestió i documentació", "T1–T8", "216", "40,0"],
            ["Anàlisi i disseny", "T9–T11", "62", "11,5"],
            ["Construcció", "T12–T21", "216", "40,0"],
            ["Proves i durciment", "T22–T23", "46", "8,5"],
            ["Total TFG", "T1–T23", "540", "100"],
        ],
        col_widths=[5.0, 3.5, 3.5, 4.0],
    )
    add_caption(doc, "Taula 7. EDT del TFG (540 h). Elaboració pròpia.")

    tasks = [
        (
            "T1. Context i abast",
            "16 h · PM · precedència: cap · materials: normativa FIB, mòdul 2.2, repositori.",
            "Redacció de la contextualització, objectius, alternatives i obstacles del "
            "lliurament 1, més les revisions del retorn (criteris comuns a la comparació, "
            "requisits verificables i DAFO de l’alternativa d’enginyeria, no de Telecogresca). "
            "Reincorporat als capítols 2 i 3.",
        ),
        (
            "T2. Planificació temporal",
            "12 h · PM · T1 < T2 · materials: mòdul 2.3, apunts de PERT.",
            "EDT, estimacions, Gantt i PERT. Correcció a 540 h i a 16 reunions T5. El Gantt "
            "i la taula de tasques comparteixen els mateixos codis.",
        ),
        (
            "T3. Pressupost i sostenibilitat",
            "14 h · PM · T2 < T3 · materials: mòduls 2.4 i 2.6, BOE 2025, Eurostat.",
            "CPA per tasca, CG, amortització, contingència del 15 % i reserva només per als "
            "riscos que gasten diners. Informe EDINSOST i tres dimensions amb PPP i vida útil.",
        ),
        (
            "T4. Integració de la fita inicial",
            "24 h · PM · T3 < T4 · materials: retorns L1–L3 i rúbrica del lliurament 4.",
            "Aquest document. Integra T1–T3, aplica les correccions i respecta el límit de "
            "30 fulls de contingut (sense portada, índex ni bibliografia).",
        ),
        (
            "T5. Reunions de seguiment",
            "20 h · PM · concurrent amb T7 i el desenvolupament · materials: calendari del director.",
            "Setze sessions de 1,25 h (16 × 1,25 = 20 h). Calendari: 3 a l’estiu (juliol, "
            "agost i tancament d’agost), 8 de quinzenals de l’1 de setembre al 21 de desembre "
            "(una per sprint S1–S8) i 5 al gener (setmanals a S9 i tancament). A cada sessió "
            "es revisen ΔH del camí crític i els indicadors de l’apartat 6.6. El lliurament 2 "
            "deia 12 × 1,25 ≠ 16 h; queda corregit.",
        ),
        (
            "T6. Fita de seguiment del TFG",
            "12 h · PM · T19, T21 < T6 · materials: Racó FIB, demo local.",
            "Informe d’estat, demostració de l’eina MCP amb un rol restringit i un de junta, "
            "i replanificació si el camí crític s’ha desviat. Punt de decisió de B2+B3.",
        ),
        (
            "T7. Redacció de la memòria",
            "90 h · TW · arrenca amb T1; es tanca després de T22 i T23 · materials: Zotero, plantilla FIB.",
            "Documentació tècnica i acadèmica concurrent des de S1. El mòdul 2.3 admet mòduls "
            "de més de 50 h si la feina és homogènia (Sabaté, 2026c). Inclou arquitectura, "
            "experiments, discussió i conclusions. No es confon amb aquest lliurament de GEP. "
            "El tancament (T7c, 28 h) és al camí crític.",
        ),
        (
            "T8. Preparació i defensa",
            "28 h · TW · T7 < T8 · materials: aula, diapositives.",
            "Guions, assaig cronometrat i lectura el 28 de gener de 2027. Les 16 h de S10 "
            "més 12 h prèvies cobreixen assaig i recull de preguntes del director.",
        ),
        (
            "T9. Requisits i arquitectura de referència",
            "22 h · SA · S0 · materials: docs MCP, Qdrant i PostgreSQL.",
            "Actors, invariant INV-1, pila PostgreSQL + Qdrant + MinIO + MCP i payload opac. "
            "T11 ho concreta en SQL.",
        ),
        (
            "T10. Estat de l’art RAG, RBAC i MCP",
            "20 h · SA · concurrent amb T9 i T7 · materials: Lewis et al. (2020), Sandhu et al. (1996), Anthropic (2025).",
            "Lectura i fitxes dels tres eixos del TFG. Es pot congelar (B7) si el Q1 pressiona "
            "T19–T21; la memòria n’hereta les fitxes ja fetes.",
        ),
        (
            "T11. Disseny de l’esquema i de les invariants",
            "20 h · SA · T9 < T11 · materials: PostgreSQL 16, Qdrant.",
            "SQL de registre, chunks, role_permissions, audit_logs; payload Qdrant "
            "(chunk_id, document_id, chunk_index, tag, source_type); claus de MinIO; ordre "
            "de writes. Un canvi de grants no ha de reembedir.",
        ),
        (
            "T12. Infraestructura local",
            "16 h · DEV · T11 < T12 · materials: Docker Compose, .env.example.",
            "Aixecar PostgreSQL, Qdrant i MinIO, aplicar migracions i comprovar salut. "
            "Tancament: docker compose ps verd i un pytest mínim contra Postgres.",
        ),
        (
            "T13. Ingesta de Google Drive",
            "24 h · DEV · T12 < T13 · materials: API Drive, OAuth del compte de l’autor.",
            "Descobriment de TFG/TELECOGRESCA-RAG, descàrrega o exportació i manifest local. "
            "B1 (corpus ja baixat) fa que una caiguda posterior de Drive no aturi T14–T17.",
        ),
        (
            "T14. Extracció PDF, DOC, DOCX i ODT",
            "22 h · DEV · T13 < T14 · materials: pdfplumber, olefile, filtres d’Office.",
            "Blocs de text amb localitzador de secció. S’ignoren revisions esborrades dels "
            ".doc. Resultat: extracted/*.json separable de la càrrega.",
        ),
        (
            "T15. Extracció de fulls de càlcul i redacció de DNI",
            "16 h · DEV · T14 < T15 · materials: openpyxl, xlrd.",
            "Capçaleres laterals i combinades, resum per pestanya, una fila per fragment i "
            "[DNI_REDACTAT]. El corpus real (preus, calendari, SuperSpreadsheet) deixa de "
            "ser un Excel pla.",
        ),
        (
            "T16. Fragmentació i prefix de metadades",
            "14 h · DEV · T15 < T16 · materials: tiktoken.",
            "Finestres de 256 tokens amb solapament de 24. Prefix de fitxer, secció o "
            "pestanya. Una fila de full no es parteix entre dos chunks.",
        ),
        (
            "T17. Càrrega idempotent",
            "22 h · DEV · T16 < T17 · materials: MinIO, psycopg, client Qdrant.",
            "Ordre MinIO → PostgreSQL → Qdrant; lots de 100 punts; hash SHA-256. Una segona "
            "càrrega sense --force no crea files noves si el hash coincideix (mitigació de R-03).",
        ),
        (
            "T18. Cerca híbrida i rerànquing",
            "20 h · DEV · T17 < T18 · materials: text-embedding-3-small, BM25 local, FlashRank.",
            "Vectors named dense (1536, cosine) i bm25 (hash CRC-32). Fusió RRF top-50 i "
            "rerànquing FlashRank top-10. El text es llegeix sempre de PostgreSQL.",
        ),
        (
            "T19. Frontera MCP i RBAC",
            "32 h · DEV · T18 < T19 · materials: SDK MCP, esquema de grants.",
            "Servidor com a resource server: verifier OAuth o, en local i amb flag explícit, "
            "Bearer role:<secció>. Resolució d’etiquetes, prefiltre a Qdrant, re-check a "
            "PostgreSQL i auditoria. Tasca de més risc del camí crític (factor ~1,5) i pla B2.",
        ),
        (
            "T20. Connector de correu",
            "26 h · DEV · T19 < T20; pot solapar T21 · materials: Gmail API / IMAP.",
            "Ingesta de fils, neteja de citacions i etiquetatge. Holgura de 22 h. Primer "
            "candidat a reducció d’abast (B3): si s’activa, el producte mínim (Drive + RAG + "
            "ask MCP) es conserva.",
        ),
        (
            "T21. Eina MCP de recuperació",
            "24 h · DEV · T19 < T21 · materials: eines search/ask/get_chunk.",
            "Pregunta en llenguatge natural, cites de fitxer, fil de conversa i denegació "
            "fail-closed. Sense T21 no hi ha demo de T6 ni joc de T22.",
        ),
        (
            "T22. Avaluació qualitativa del RAG",
            "24 h · TEST · T18, T21 < T22 · materials: joc de consultes del corpus real.",
            "Preguntes d’entitats, llistes, actes i casos RBAC (junta vs secció). Criteri: "
            "percentatge de respostes amb cita de fitxer correcta. Si queda per sota del 70 %, "
            "B4 (+8 h sobre l’holgura de T20).",
        ),
        (
            "T23. Proves d’integració i durciment",
            "22 h · TEST · T21 < T23 · materials: pytest, recàrrega --force.",
            "Bateria d’integració, límits de payload (B5: lots de 25 si Qdrant rebutja 32 MiB) "
            "i comprovació que MinIO no apareix al catàleg MCP. Holgura de 2 h.",
        ),
    ]
    for title, meta, body in tasks:
        add_h(doc, title, 3)
        add_p(doc, meta)
        add_p(doc, body)

    add_h(doc, "5.4 Taula resum, precedències i perfils", 2)
    add_p(
        doc,
        "Les dues taules següents substitueixen la taula única de sis columnes del primer "
        "esborrany, que a Drive es veia d’una sola columna i no aportava la informació. "
        "Dependències formals: T1 < T2 < T3 < T4; T9 < T11 < T12 < T13 < T14 < T15 < T16 "
        "< T17 < T18 < T19; T19 < T20; T19 < T21; T18, T21 < T22; T21 < T23; T19, T21 < T6; "
        "T22, T23 < tancament de T7 < T8. T5 i T7 s’executen en paral·lel al desenvolupament.",
    )
    add_table(
        doc,
        ["Codi", "Tasca", "h", "Perfil"],
        [
            ["T1", "Context i abast", "16", "PM"],
            ["T2", "Planificació temporal", "12", "PM"],
            ["T3", "Pressupost i sostenibilitat", "14", "PM"],
            ["T4", "Integració fita inicial", "24", "PM"],
            ["T5", "Reunions de seguiment", "20", "PM"],
            ["T6", "Fita de seguiment TFG", "12", "PM"],
            ["T7", "Memòria", "90", "TW"],
            ["T8", "Defensa", "28", "TW"],
            ["T9", "Requisits i arquitectura", "22", "SA"],
            ["T10", "Estat de l’art", "20", "SA"],
            ["T11", "Esquema i invariants", "20", "SA"],
            ["T12", "Infraestructura Docker", "16", "DEV"],
            ["T13", "Ingesta Drive", "24", "DEV"],
            ["T14", "Extracció documents", "22", "DEV"],
            ["T15", "Excel i DNI", "16", "DEV"],
            ["T16", "Fragmentació", "14", "DEV"],
            ["T17", "Loader idempotent", "22", "DEV"],
            ["T18", "Híbrid i rerank", "20", "DEV"],
            ["T19", "MCP i RBAC", "32", "DEV"],
            ["T20", "Connector correu", "26", "DEV"],
            ["T21", "Eina de recuperació", "24", "DEV"],
            ["T22", "Avaluació RAG", "24", "TEST"],
            ["T23", "Integració i durciment", "22", "TEST"],
            ["", "Total", "540", ""],
        ],
        col_widths=[2.2, 7.3, 2.5, 4.0],
    )
    add_caption(doc, "Taula 8. Resum de tasques (540 h). Elaboració pròpia.")
    add_table(
        doc,
        ["Codi", "Precedència (final–inici)", "Materials específics"],
        [
            ["T1", "—", "Bibliografia FIB, repositori"],
            ["T2", "T1", "Apunts GEP 2.3"],
            ["T3", "T2", "Mòduls 2.4 i 2.6, BOE, Eurostat"],
            ["T4", "T3", "Retorns L1–L3, rúbrica L4"],
            ["T5", "Cicle (no bloqueja el desenvolupament)", "Calendari del director"],
            ["T6", "T19, T21", "Racó, demo local"],
            ["T7", "Inici T1; tancament T22 i T23", "Zotero, plantilla FIB"],
            ["T8", "T7", "Aula, diapositives"],
            ["T9", "— (S0)", "Docs MCP i Qdrant"],
            ["T10", "— (paral·lel a T9/T7)", "Articles RAG/RBAC/MCP"],
            ["T11", "T9", "PostgreSQL, Qdrant"],
            ["T12", "T11", "Docker Compose"],
            ["T13", "T12", "API Drive, OAuth"],
            ["T14", "T13", "pdfplumber, olefile"],
            ["T15", "T14", "openpyxl, xlrd"],
            ["T16", "T15", "tiktoken"],
            ["T17", "T16", "MinIO, psycopg, Qdrant"],
            ["T18", "T17", "FlashRank, OpenAI"],
            ["T19", "T18", "SDK MCP"],
            ["T20", "T19 (holgura 22 h)", "Gmail API / IMAP"],
            ["T21", "T19", "MCP, PostgreSQL"],
            ["T22", "T18, T21", "Joc de consultes del corpus"],
            ["T23", "T21 (holgura 2 h)", "pytest"],
        ],
        col_widths=[2.2, 6.3, 7.5],
    )
    add_caption(doc, "Taula 9. Precedències i recursos específics. Elaboració pròpia.")
    add_table(
        doc,
        ["Perfil", "Tasques", "Hores", "Paper de l’autor"],
        [
            ["PM · cap de projecte", "T1–T6", "98", "Planifica, pressuposta, integra GEP i fa seguiment"],
            ["SA · analista / arquitecte", "T9–T11", "62", "Requisits, estat de l’art, esquema"],
            ["DEV · programador", "T12–T21", "216", "Pila, ingesta, RAG i MCP"],
            ["TEST · tester", "T22–T23", "46", "Avalua RAG i durciment"],
            ["TW · redactor tècnic", "T7–T8", "118", "Memòria i defensa"],
            ["Total", "", "540", "Un sol recurs humà"],
        ],
        col_widths=[4.5, 3.0, 2.5, 6.0],
    )
    add_caption(doc, "Taula 10. Hores per perfil executat per l’autor. Elaboració pròpia.")

    add_h(doc, "5.5 Estimacions, Gantt, sprints i PERT", 2)
    add_p(
        doc,
        "Les hores de construcció es justifiquen per analogia amb T13–T18 ja executades. "
        "T12–T18 es consideren risc baix (+10 % ja incorporat). T19 i T20 porten factor de "
        "risc ~1,5. T7 (90 h) absorbeix la memòria d’un TFG de 18 ECTS, repartida al llarg "
        "del curs més un tancament T7c de 28 h al camí crític. La Figura 1 i la Taula 8 "
        "comparteixen els mateixos codis i les mateixes hores: una barra de N dies = 4N h.",
    )
    if gantt.exists():
        doc.add_picture(str(gantt), width=Inches(6.3))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_caption(
        doc,
        "Figura 1. Diagrama de Gantt del TFG (sprints a l’eix temporal; T5 i T7 intermitents; "
        "540 h). Elaboració pròpia.",
    )
    add_p(
        doc,
        "Concurrència real: T5 i T7 ocupen el període lectiu; T10 solapa T12–T14; T20 solapa "
        "T21–T23; T22 i T23 avancen en paral·lel després de T21. El desenvolupament no espera "
        "la memòria ni les reunions bloquegen el codi.",
    )
    add_table(
        doc,
        ["Sprint", "Dates", "Contingut principal"],
        [
            ["S0", "23/06/2026 – 31/08/2026", "T9, T11, T5 d’estiu (exploració i arquitectura)"],
            ["S1", "01/09/2026 – 14/09/2026", "T1, T10, T12, T13; arrenca T7"],
            ["S2", "15/09/2026 – 28/09/2026", "T2, T14, T15"],
            ["S3", "29/09/2026 – 12/10/2026", "T3, T16, T17"],
            ["S4", "13/10/2026 – 26/10/2026", "T4, T18; inicia T19"],
            ["S5", "27/10/2026 – 09/11/2026", "T19, T21"],
            ["S6", "10/11/2026 – 23/11/2026", "T21, T22, T23; inicia T20"],
            ["S7", "24/11/2026 – 07/12/2026", "T20, T22, T23, T6"],
            ["S8", "08/12/2026 – 21/12/2026", "Tancament d’enginyeria i T7"],
            ["S9", "07/01/2027 – 16/01/2027", "T7c (tancament memòria) i T5 setmanals"],
            ["S10", "19/01/2027 – 28/01/2027", "T8 defensa"],
        ],
        col_widths=[2.2, 5.3, 8.5],
    )
    add_caption(doc, "Taula 11. Sprints, dates i contingut. Elaboració pròpia.")
    add_p(
        doc,
        "PERT del tram restant a partir del 21/10/2026, amb MIC/MAC en hores des de l’inici "
        "d’aquest tram (Sabaté, 2026c). Camí crític: T19 (32 h) – T21 (24) – T22 (24) – T7c "
        "(28) – T8 (28) = 136 h ≈ 34 dies laborables. Qualsevol retard de T19 o T21 desplaça "
        "la lectura. Holgura de T20: H = 80 − 32 − 26 = 22 h. Holgura de T23: H = 80 − 56 − 22 "
        "= 2 h.",
    )
    if pert.exists():
        doc.add_picture(str(pert), width=Inches(6.3))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_caption(doc, "Figura 2. Graf PERT del tram restant (T19–T8). Elaboració pròpia.")
    add_table(
        doc,
        ["Activitat", "Durada (h)", "MIC → MAC (fi)", "Holgura (h)", "Crític"],
        [
            ["T19 MCP/RBAC", "32", "0 → 32", "0", "Sí"],
            ["T21 Eina de recuperació", "24", "32 → 56", "0", "Sí"],
            ["T22 Avaluació RAG", "24", "56 → 80", "0", "Sí"],
            ["T23 Dureciment", "22", "56 → 78 (MAC fi 80)", "2", "No"],
            ["T20 Connector correu", "26", "32 → 58 (MAC fi 80)", "22", "No"],
            ["T7c Tancament memòria", "28", "80 → 108", "0", "Sí"],
            ["T8 Defensa", "28", "108 → 136", "0", "Sí"],
        ],
        col_widths=[4.2, 2.6, 4.4, 2.4, 2.4],
    )
    add_caption(doc, "Taula 12. PERT compacte amb MIC/MAC i holgura. Elaboració pròpia.")
    add_p(
        doc,
        "Control a cada T5: es compara hores reals i programades del camí crític. Si ΔH > 8 h "
        "en una sola T5, s’activa el pla B el mateix dia; si es repeteix a la T5 següent, es "
        "reestima el tram i, si cal, s’executen B2+B3.",
    )

    add_h(doc, "5.6 Gestió del risc i plans B", 2)
    add_p(
        doc,
        "Els plans B no entren al Gantt (Sabaté, 2026c). Enllacen amb els riscos del "
        "lliurament 1 (apartat 3.4). La sobreestimació de T19 (32 h) i T20 (26 h) és el "
        "primer matalàs. Amb B2+B3 el producte mínim (Drive + RAG híbrid + ask MCP amb RBAC) "
        "conserva T7c i T8. El dipòsit el 16/01/2027 i la lectura el 28/01/2027 es consideren "
        "viables.",
    )
    add_table(
        doc,
        ["Risc L1", "Pla B", "Quan s’activa", "Efecte"],
        [
            ["R-01 Drive / OAuth", "B1. Continuar amb el corpus local i el manifest", "Drive caigut > 2 dies", "0 h al crític (T13 feta)"],
            ["R-05 SDK MCP / OAuth", "B2. Bearer local role:<secció>; documentar OAuth com a treball futur", "T19 ΔH > 8 h a la T5", "−8 a −12 h a T19"],
            ["R-06 / correu T20", "B3. Treure T20 de l’abast", "T20 bloqueja T21 o T7c", "0 h al crític; −26 h DEV"],
            ["R-04 Qualitat RAG", "B4. +8 h a T18/T22 (rechunk, top-k)", "T22 < 70 % cites correctes", "+8 h sobre holgura T20; +API"],
            ["R-03 Payload Qdrant", "B5. Lots de 25 punts", "Error > 32 MiB", "+4 h a T23"],
            ["R-06 Director", "B6. Seguiment asíncron i una sessió de tancament", "2 T5 cancel·lades", "T5 comprimible"],
            ["R-06 Sobrecàrrega Q1", "B7. Congelar T10 i prioritzar T19–T21", "El lectiu desplaça el crític", "0 h al crític"],
        ],
        col_widths=[3.4, 5.2, 3.8, 3.6],
    )
    add_caption(doc, "Taula 13. Plans B traçats als riscos del lliurament 1. Elaboració pròpia.")

    # ----- 6. Economia (L3, 540 h) -----
    add_h(doc, "6. Gestió econòmica (pressupost)", 1)
    add_p(
        doc,
        "Aquest capítol és el lliurament 3 integrat, recalculat a 540 h i amb les correccions "
        "de fonts, criteri de reserva i control de gestió. Estructura del Mòdul 2.4 (Sabaté, "
        "2026b): identificació, CPA per tasca, costos genèrics, amortització, contingència "
        "del 15 %, reserva d’imprevistos i control. No s’inventen partides: Cursor Prèmium "
        "són 20 €/mes i OpenAI el càrrec real de 5 €.",
    )

    add_h(doc, "6.1 Identificació dels costos", 2)
    add_p(
        doc,
        "Cinc blocs. (1) Personal per activitat: una partida per cada fila del Gantt, amb "
        "el perfil de l’autor i la tarifa empresa. (2) Costos genèrics globals, no "
        "desglossats per tasca (API, Cursor, electricitat, internet). (3) Amortització de "
        "maquinari ja en propietat. (4) Contingència del 15 % sobre el subtotal. (5) Reserva "
        "d’imprevistos només per als riscos que, si es materialitzen, gasten hores DEV o API "
        "de més. R-01, B3, B6 i B7 redueixen abast o consumeixen holgura: valor esperat 0 €.",
    )

    add_h(doc, "6.2 Cost de personal per activitat", 2)
    add_p(
        doc,
        "Les tarifes brutes parteixen del XVI Conveni col·lectiu estatal d’empreses de "
        "consultoria (Boletín Oficial del Estado, 2025), perfil júnior–mitjà, convertides "
        "amb 1.720 h/any. Cost empresa = brut × 1,3 (Sabaté, 2026b), que incorpora la "
        "Seguretat Social a càrrec de l’empresa. PM: 36.120 € → 21,00 €/h → 27,30. SA: "
        "31.820 € → 18,50 → 24,05. DEV: 27.520 € → 16,00 → 20,80. TEST: 24.940 € → 14,50 → "
        "18,85. TW: 22.360 € → 13,00 → 16,90.",
    )
    add_table(
        doc,
        ["Perfil", "Brut anual €", "Brut €/h", "Empresa €/h"],
        [
            ["PM · cap de projecte", "36.120", "21,00", "27,30"],
            ["SA · analista", "31.820", "18,50", "24,05"],
            ["DEV · programador", "27.520", "16,00", "20,80"],
            ["TEST · tester", "24.940", "14,50", "18,85"],
            ["TW · redactor", "22.360", "13,00", "16,90"],
        ],
        col_widths=[5.0, 3.7, 3.7, 3.6],
    )
    add_caption(doc, "Taula 14. Tarifes horàries (BOE 2025, ×1,3). Elaboració pròpia.")
    add_p(
        doc,
        "El CPA de cada tasca és hores × tarifa empresa del perfil. La suma ha de ser "
        "11.520,60 € i 540 h; qualsevol desajust indicaria que el Gantt i el pressupost "
        "no comparteixen les mateixes hores.",
    )
    add_table(
        doc,
        ["Codi", "h", "€/h", "CPA €"],
        [
            ["T1 PM", "16", "27,30", "436,80"],
            ["T2 PM", "12", "27,30", "327,60"],
            ["T3 PM", "14", "27,30", "382,20"],
            ["T4 PM", "24", "27,30", "655,20"],
            ["T5 PM", "20", "27,30", "546,00"],
            ["T6 PM", "12", "27,30", "327,60"],
            ["T7 TW", "90", "16,90", "1.521,00"],
            ["T8 TW", "28", "16,90", "473,20"],
            ["T9 SA", "22", "24,05", "529,10"],
            ["T10 SA", "20", "24,05", "481,00"],
            ["T11 SA", "20", "24,05", "481,00"],
            ["T12 DEV", "16", "20,80", "332,80"],
            ["T13 DEV", "24", "20,80", "499,20"],
            ["T14 DEV", "22", "20,80", "457,60"],
            ["T15 DEV", "16", "20,80", "332,80"],
            ["T16 DEV", "14", "20,80", "291,20"],
            ["T17 DEV", "22", "20,80", "457,60"],
            ["T18 DEV", "20", "20,80", "416,00"],
            ["T19 DEV", "32", "20,80", "665,60"],
            ["T20 DEV", "26", "20,80", "540,80"],
            ["T21 DEV", "24", "20,80", "499,20"],
            ["T22 TEST", "24", "18,85", "452,40"],
            ["T23 TEST", "22", "18,85", "414,70"],
            ["Total", "540", "", "11.520,60"],
        ],
        col_widths=[4.0, 4.0, 4.0, 4.0],
    )
    add_caption(doc, "Taula 15. CPA per tasca del Gantt. Elaboració pròpia.")
    add_table(
        doc,
        ["Perfil", "Hores", "€/h", "CPA €"],
        [
            ["PM", "98", "27,30", "2.675,40"],
            ["SA", "62", "24,05", "1.491,10"],
            ["DEV", "216", "20,80", "4.492,80"],
            ["TEST", "46", "18,85", "867,10"],
            ["TW", "118", "16,90", "1.994,20"],
            ["Total", "540", "", "11.520,60"],
        ],
        col_widths=[4.0, 4.0, 4.0, 4.0],
    )
    add_caption(doc, "Taula 16. CPA agregat per perfil (comprova la Taula 15). Elaboració pròpia.")

    add_h(doc, "6.3 Costos genèrics", 2)
    add_p(
        doc,
        "Els CG no es desglossen per tasca. OpenAI és un càrrec registrat de 5,00 €. Cursor "
        "Prèmium és 20 €/mes × 8 mesos (juny 2026 – gener 2027) = 160,00 €. L’electricitat "
        "s’estima a 100 W × 540 h = 54 kWh × 0,18 €/kWh = 9,72 € (Eurostat, 2025). Internet "
        "imputa el 25 % d’una quota de 50 €/mes × 8 = 100,00 €. No hi ha transport específic "
        "del projecte (el treball és remot) ni lloguer de local.",
    )
    add_table(
        doc,
        ["Partida", "Càlcul", "Import €"],
        [
            ["Saldo API OpenAI", "Càrrec registrat", "5,00"],
            ["Cursor Prèmium", "20 €/mes × 8 mesos", "160,00"],
            ["Electricitat", "0,10 kW × 540 h × 0,18 €/kWh", "9,72"],
            ["Internet (25 % de la quota)", "50 € × 8 × 0,25", "100,00"],
            ["Total CG (sense amortització)", "", "274,72"],
        ],
        col_widths=[5.5, 6.5, 4.0],
    )
    add_caption(doc, "Taula 17. Costos genèrics. Elaboració pròpia.")

    add_h(doc, "6.4 Amortitzacions", 2)
    add_p(
        doc,
        "El maquinari ja és en propietat; s’amortitza només la fracció d’ús. Vida útil: "
        "4 anys × 8 h/dia × 365 = 11.680 h (Sabaté, 2026b). Amortització = valor × 540 / "
        "11.680. El programari de la pila és lliure i s’amortitza a 0 €. No es compra "
        "maquinari nou.",
    )
    add_table(
        doc,
        ["Recurs", "Valor €", "Ús (h)", "Amortització €"],
        [
            ["Portàtil", "1.500", "540", "69,35"],
            ["Monitor i perifèrics", "300", "540", "13,87"],
            ["Programari lliure (Docker, PG, Qdrant, MinIO, Python, Zotero)", "0", "540", "0,00"],
            ["Total", "1.800", "540", "83,22"],
        ],
        col_widths=[8.0, 2.6, 2.6, 2.8],
    )
    add_caption(doc, "Taula 18. Amortitzacions. Elaboració pròpia.")

    add_h(doc, "6.5 Contingència, imprevistos i total", 2)
    add_p(
        doc,
        "Subtotal = CPA + CG + amortització = 11.520,60 + 274,72 + 83,22 = 11.878,54 €. "
        "Contingència del 15 % = 1.781,78 €, rati habitual del sector quan el detall és per "
        "tasca. La reserva només valora riscos que gasten diners: B2 (10 h DEV × 20,80 × 0,25 "
        "= 52,00 €), B4 (8 h DEV + 5 € API × 0,30 = 51,42 €) i B5 (4 h DEV × 0,20 = 16,64 €). "
        "Total reserva = 120,06 €.",
    )
    add_table(
        doc,
        ["Risc / pla B", "Cost si succeeix €", "p", "Valor esperat €"],
        [
            ["R-05 / B2 (10 h DEV)", "208,00", "0,25", "52,00"],
            ["R-04 / B4 (8 h DEV + 5 € API)", "171,40", "0,30", "51,42"],
            ["R-03 / B5 (4 h DEV)", "83,20", "0,20", "16,64"],
            ["R-01, B3, B6, B7 (no gasten)", "0,00", "—", "0,00"],
            ["Total reserva", "", "", "120,06"],
        ],
        col_widths=[6.0, 4.0, 2.4, 3.6],
    )
    add_caption(doc, "Taula 19. Reserva d’imprevistos. Elaboració pròpia.")
    add_table(
        doc,
        ["Concepte", "Import €"],
        [
            ["CPA (23 tasques, 540 h)", "11.520,60"],
            ["Costos genèrics", "274,72"],
            ["Amortització de maquinari", "83,22"],
            ["Subtotal", "11.878,54"],
            ["Contingència 15 %", "1.781,78"],
            ["Reserva d’imprevistos", "120,06"],
            ["Pressupost total", "13.780,38"],
        ],
        col_widths=[10.0, 6.0],
    )
    add_caption(doc, "Taula 20. Pressupost consolidat. Elaboració pròpia.")

    add_h(doc, "6.6 Control de gestió", 2)
    add_p(
        doc,
        "Periodicitat. Presa de dades cada divendres i revisió a cada T5 (setze punts). "
        "Responsable de recollir: l’autor en perfil PM. Responsable de validar: l’autor a la "
        "T5, amb el director com a contrast d’abast. Fonts: full de temps, extractes d’API i "
        "Cursor, i factura de la llum.",
    )
    add_p(
        doc,
        "Indicadors. Dh,i = (Hreal,i − Hplan,i) × CostEmpresa_i. DCPA = Σ CPAreal − Σ CPAplan. "
        "DCG = CGreal − CGplan. Dcont = ús de la contingència / 1.781,78 €. Dres = ús de la "
        "reserva / 120,06 €. DT = executat − 13.780,38 €. Les hores es controlen amb el Gantt. "
        "Els CG, amb factures. La contingència no finança un canvi d’abast. La reserva només "
        "es toca si s’activa B2, B4 o B5.",
    )
    add_table(
        doc,
        ["Partida", "Llindar", "Acció correctora"],
        [
            ["Hores d’una tasca", "|Dh,i| > 10 % de Hplan,i", "Reestimar a la T5; si és crítica, pla B"],
            ["Camí crític", "ΔH > 8 h en una T5", "Activar B2 o B4 el mateix dia"],
            ["CPA acumulat", "|DCPA| > 8 %", "Reassignar hores; no contractar"],
            ["CG (API / Cursor)", "DCG > 20 €", "Aturar crides no essencials"],
            ["Contingència", "Dcont > 50 % abans de T22", "Congelar abast no crític (B3, B7)"],
            ["Reserva", "Qualsevol ús", "Anotar el risc; no reomplir"],
        ],
        col_widths=[4.0, 5.0, 7.0],
    )
    add_caption(doc, "Taula 21. Llindars i accions per partida. Elaboració pròpia.")

    # ----- 7. Sostenibilitat (L3) -----
    add_h(doc, "7. Informe de sostenibilitat", 1)
    add_p(
        doc,
        "Correspondència amb la fita inicial de l’informe (files I; Sabaté, 2026d). S’ha "
        "respost l’enquesta EDINSOST (https://bit.ly/3wZjPLw). El professorat de GEP no "
        "avalua el contingut d’aquest capítol, només si s’ha fet; el director i el tribunal "
        "el tornaran a mirar a les fites del TFG. Cada dimensió es desglossa en projecte "
        "posat en producció (PPP) i vida útil, com exigeix el mòdul 2.6.",
    )
    add_h(doc, "7.1 Autoavaluació de la competència", 2)
    add_p(
        doc,
        "He fet l’enquesta EDINSOST. Em veig més còmode amb la part tècnica que amb posar "
        "números a l’impacte ambiental o al cost a llarg termini.",
    )
    add_p(
        doc,
        "El que crec que he fet bé és no pujar el corpus a un servei de fora: tot corre "
        "en local (Qdrant, MinIO, BM25, FlashRank). És una qüestió de privacitat i també "
        "de no gastar còmput al núvol. Al pressupost he posat el que pago de veritat, "
        "5 € d’OpenAI i 20 € al mes de Cursor, no partides inventades.",
    )
    add_p(
        doc,
        "El que em falta: no sabria calcular els kg de CO2 d’una crida d’embedding, ni què "
        "costaria mantenir el sistema d’aquí cinc anys si a Telecogresca no hi ha ningú "
        "d’informàtica. L’electricitat que he posat és una estimació. I en la part social "
        "l’enquesta m’ha fet veure que dir que «és útil» no n’hi ha prou: cal pensar qui "
        "no hi accedeix, per exemple qui no té l’eina MCP o una junta nova que no conegui "
        "els permisos.",
    )
    add_p(
        doc,
        "De moment em queden tres coses: les dades es queden aquí, a la memòria apuntaré "
        "kWh i crides d’API, i deixaré un manual per si algú l’ha d’engegar després de mi.",
    )
    add_h(doc, "7.2 Dimensió econòmica", 2)
    add_h(doc, "7.2.1 Projecte posat en producció", 3)
    add_p(
        doc,
        "El cost estimat de realitzar el projecte és 13.780,38 € (Taula 20), dominat pel "
        "CPA d’un sol estudiant valorat a preu de consultoria júnior (11.520,60 €). El "
        "desembors real de caixa és d’un altre ordre: uns 165 € de Cursor i OpenAI, més "
        "electricitat i una fracció d’internet. El pressupost GEP mostra el cost "
        "d’oportunitat si aquella feina es contractés, no el que pagarà Telecogresca. No "
        "hi ha llicències de programari propietari ni compra de maquinari. El factor que "
        "més encareix el projecte és el temps de l’autor; el que més l’abarateix, haver "
        "reutilitzat el portàtil i peces obertes.",
    )
    add_h(doc, "7.2.2 Vida útil", 3)
    add_p(
        doc,
        "Avui l’associació «paga» amb temps de junta (cercar a Drive, preguntar a qui ho "
        "recorda) o, si volgués un RAG comercial, amb llicència per seient i cessió del "
        "corpus. La solució millora el cost d’explotació perquè no hi ha quota per usuari "
        "i el rerànquing és local; el cost recurrent esperat és l’API d’embeddings/"
        "generació i, si es vol deixar el portàtil engegat, un VPS modest. No millora el "
        "cost davant «no fer res» (zero euros); millora el cost davant un SaaS i davant "
        "les hores perdudes de junta a cada relleu. El risc econòmic a cinc anys és que "
        "ningú de l’associació sàpiga operar Docker: per això el compromís (3) de l’apartat "
        "7.1 és un manual d’operació.",
    )
    add_h(doc, "7.3 Dimensió ambiental", 2)
    add_h(doc, "7.3.1 Projecte posat en producció", 3)
    add_p(
        doc,
        "S’ha estimat l’impacte del desenvolupament: 54 kWh al portàtil (9,72 € i l’ordre "
        "de 10–20 kg CO2e amb un factor 0,2–0,3 kg/kWh de mix elèctric espanyol; la xifra "
        "és orientativa, no un ACV). No s’ha comprat maquinari: es reutilitza el portàtil "
        "i el monitor. Docker local evita una flota al núvol durant el TFG. Mesures de "
        "minimització ja aplicades: FlashRank i BM25 al CPU, lots d’upsert de 100 punts, "
        "embedder determinista a les proves (zero crides d’API al pytest) i una sola "
        "col·lecció Qdrant.",
    )
    add_h(doc, "7.3.2 Vida útil", 3)
    add_p(
        doc,
        "L’estat de l’art comercial concentra el còmput —i el corpus— al proveïdor. La "
        "solució millora ambientalment si l’explotació es queda en un sol host i no "
        "reindexa el corpus a cada pregunta. Empitjoraria si es deixés un índex duplicat "
        "al núvol o si es reembedís tot el Drive a cada relleu de junta. Criteri "
        "d’operació: una col·lecció, reindexació només amb --force quan canviï el "
        "document, i no exposar MinIO (evita còpies extra del brut). El compromís (2) "
        "de l’apartat 7.1 és mesurar kWh i crides d’API a la memòria final.",
    )
    add_h(doc, "7.4 Dimensió social", 2)
    add_h(doc, "7.4.1 Projecte posat en producció", 3)
    add_p(
        doc,
        "Personalment el projecte m’obliga a tancar el cicle d’Enginyeria del Software: "
        "invariants, proves fail-closed, auditoria i una frontera d’autorització real, no "
        "un RAG de demostració. També m’enfronta a un client no fictici —una associació "
        "amb relleu anual i documents sensibles— i a la normativa FIB de 540 h. El que he "
        "après de l’enquesta EDINSOST és que «el sistema és útil» no equival a "
        "sostenibilitat social: cal preguntar qui queda exclòs (membres sense amfitrió "
        "MCP, seccions sense etiqueta, juntes que no documentin els grants).",
    )
    add_h(doc, "7.4.2 Vida útil", 3)
    add_p(
        doc,
        "Avui el problema social és la pèrdua de memòria institucional i el risc de filtrar "
        "actes de junta a qualsevol membre. La millora de qualitat de vida és temps de junta "
        "(consultar en lloc de rebuscar) i confidencialitat entre seccions. La necessitat "
        "és real mentre el relleu de càrrecs sigui anual i el corpus creixi; no ho seria en "
        "un grup de cinc persones amb una sola carpeta pública. Telecogresca no és aquest "
        "cas. El sistema no substitueix l’acord polític sobre qui pot llegir què: només "
        "l’aplica. El perill social a cinc anys és un RBAC abandonat (grants obsolets): el "
        "manual ha d’incloure el procediment de donar i treure un rol.",
    )

    add_h(doc, "8. Referències", 1)
    add_p(
        doc,
        "Les cites in-text segueixen (Cognom, any). La llista s’ordena alfabèticament i "
        "comparteix un sol estil.",
        italic=True,
        size=10,
    )
    refs = [
        "Anthropic (2025). Model Context Protocol specification. https://modelcontextprotocol.io",
        "Boletín Oficial del Estado (2025). XVI Convenio colectivo estatal de empresas de consultoría, tecnologías de la información y estudios de mercado y de la opinión pública. Madrid: BOE.",
        "Eurostat (2025). Electricity prices for household consumers. Luxemburg: Unió Europea.",
        "Facultat d’Informàtica de Barcelona (2024). Normativa del Treball de Fi de Grau. Article 24. Barcelona: UPC.",
        "Hardt, D. (2012). The OAuth 2.0 Authorization Framework. RFC 6749. IETF.",
        "Lewis, P.; Perez, E.; Piktus, A.; Petroni, F.; Karpukhin, V.; Goyal, N.; Küttler, H.; Lewis, M.; Yih, W.; Rocktäschel, T.; Riedel, S.; Kiela, D. (2020). Retrieval-augmented generation for knowledge-intensive NLP tasks. Advances in Neural Information Processing Systems, 33, 9459–9474.",
        "Mendelow, A. L. (1991). Environmental scanning: the impact of the stakeholder concept. Proceedings of the 2nd International Conference on Information Systems. Cambridge, MA.",
        "OWASP Foundation (2025). OWASP Top 10 for Large Language Model Applications. https://owasp.org",
        "Parlament Europeu i Consell (2016). Reglament (UE) 2016/679 (RGPD). Diari Oficial de la Unió Europea, L 119.",
        "Project Management Institute (2021). A Guide to the Project Management Body of Knowledge (PMBOK Guide) (7a ed.). Newtown Square: PMI.",
        "Rodríguez, J. R.; García, J.; Lamarca, I. (2007). Gestión de proyectos informáticos: métodos, herramientas y casos. Barcelona: Editorial UOC.",
        "Sabaté, F. (2026a). Mòdul 2.2. Gestió de l’abast. GEP, DOE, FIB-UPC.",
        "Sabaté, F. (2026b). Mòdul 2.4. Gestió econòmica del projecte informàtic. GEP, DOE, FIB-UPC.",
        "Sabaté, F. (2026c). Mòdul 2.3. Gestió del temps / Construcció de PERTs. GEP, DOE, FIB-UPC.",
        "Sabaté, F. (2026d). Mòdul 2.6. L’informe de sostenibilitat del TFG. GEP, DOE, FIB-UPC.",
        "Sandhu, R. S.; Coyne, E. J.; Feinstein, H. L.; Youman, C. E. (1996). Role-based access control models. IEEE Computer, 29(2), 38–47.",
        "Schwaber, K.; Sutherland, J. (2020). The Scrum Guide. https://scrumguides.org",
    ]
    for ref in refs:
        add_p(doc, ref)


def patch_table_index(doc: Document) -> None:
    """Actualitza només les línies de l'índex de taules (no el cos dels cap. 1–3)."""
    mapping = {
        2: "Taula 2. Riscos d’abast (apartat 3.4).",
        3: "Taula 3. Rituals de treball.",
        4: "Taula 4. Mètriques de seguiment.",
        5: "Taula 5. Calendari i absorció de les 540 h.",
        6: "Taula 6. Recursos humans i materials.",
        7: "Taula 7. EDT del TFG (540 h).",
        8: "Taula 8. Resum de tasques.",
        9: "Taula 9. Precedències i recursos específics.",
        10: "Taula 10. Hores per perfil.",
        11: "Taula 11. Sprints, dates i contingut.",
        12: "Taula 12. PERT compacte (MIC/MAC i holgura).",
        13: "Taula 13. Plans B.",
        14: "Taula 14. Tarifes horàries (BOE 2025).",
        15: "Taula 15. CPA per tasca.",
        16: "Taula 16. CPA agregat per perfil.",
        17: "Taula 17. Costos genèrics.",
        18: "Taula 18. Amortitzacions.",
        19: "Taula 19. Reserva d’imprevistos.",
        20: "Taula 20. Pressupost consolidat.",
    }
    in_index = False
    t20_el = None
    for p in doc.paragraphs:
        raw = p.text.strip()
        if raw.startswith("Índex de taules"):
            in_index = True
            continue
        if in_index and p.style and str(p.style.name).startswith("Heading"):
            break
        if not in_index or not raw.startswith("Taula "):
            continue
        try:
            n = int(raw.split()[1].rstrip("."))
        except (IndexError, ValueError):
            continue
        if n in mapping and p.runs:
            p.runs[0].text = mapping[n]
            for r in p.runs[1:]:
                r.text = ""
        if n == 20:
            t20_el = p._element
    if t20_el is not None:
        clone = deepcopy(t20_el)
        first = True
        for node in clone.iter(qn("w:t")):
            if first:
                node.text = "Taula 21. Llindars i accions per partida."
                first = False
            else:
                node.text = ""
        t20_el.addnext(clone)


def main() -> Path:
    if not SRC.exists():
        raise SystemExit(f"No trobo la còpia de l'usuari: {SRC}")
    shutil.copy2(SRC, BACKUP)
    doc = Document(str(SRC))
    patch_table_index(doc)
    strip_from_chapter_4(doc)
    write_from_ch4(doc)
    doc.save(str(OUT_DOWNLOADS))
    shutil.copy2(OUT_DOWNLOADS, OUT_REPO)
    return OUT_DOWNLOADS


if __name__ == "__main__":
    print(main())
