"""Cos desenvolupat del L4: integra L1+L2+L3 amb les correccions del professorat."""

from __future__ import annotations

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches


def build(doc, *, add_p, add_h, add_table, add_caption, gantt):
    _indexes(doc, add_h, add_p)
    _ch1(doc, add_p, add_h, add_table, add_caption)
    _ch2(doc, add_p, add_h, add_table, add_caption)
    _ch3(doc, add_p, add_h, add_table, add_caption)
    _ch4(doc, add_p, add_h, add_table, add_caption)
    _ch5(doc, add_p, add_h, add_table, add_caption, gantt)
    _ch6(doc, add_p, add_h, add_table, add_caption)
    _ch7(doc, add_p, add_h, add_table, add_caption)
    _ch8(doc, add_p, add_h)


def _indexes(doc, add_h, add_p):
    add_h(doc, "Índex de figures", 1)
    for line in [
        "Figura 1. Diagrama de Gantt del TFG (540 h). Elaboració pròpia.",
        "Figura 2. Graf PERT del tram restant (T19–T8). Elaboració pròpia.",
    ]:
        add_p(doc, line, size=11)
    add_h(doc, "Índex de taules", 1)
    for line in [
        "Taula 1. Identificació i classificació dels stakeholders. Elaboració pròpia.",
        "Taula 2. Matriu interès–influència (Mendelow). Elaboració pròpia.",
        "Taula 3. Expectatives, beneficis i canal de relació. Elaboració pròpia.",
        "Taula 4. Comparació d’alternatives amb criteris comuns. Elaboració pròpia.",
        "Taula 5. Anàlisi de l’alternativa d’enginyeria. Elaboració pròpia.",
        "Taula 6. Requisits, verificació i traçabilitat. Elaboració pròpia.",
        "Taula 7. Riscos d’abast. Elaboració pròpia.",
        "Taula 8. Calendari i absorció de les 540 h. Elaboració pròpia.",
        "Taula 9. Resum de tasques. Elaboració pròpia.",
        "Taula 10. Hores per perfil. Elaboració pròpia.",
        "Taula 11. Correspondència sprint–tasca. Elaboració pròpia.",
        "Taula 12. PERT compacte. Elaboració pròpia.",
        "Taula 13. Plans B. Elaboració pròpia.",
        "Taula 14. Tarifes horàries. Elaboració pròpia a partir de BOE (2025).",
        "Taula 15. CPA per tasca. Elaboració pròpia.",
        "Taula 16. Costos genèrics. Elaboració pròpia.",
        "Taula 17. Amortitzacions. Elaboració pròpia.",
        "Taula 18. Reserva d’imprevistos. Elaboració pròpia.",
        "Taula 19. Pressupost consolidat. Elaboració pròpia.",
        "Taula 20. Llindars de control. Elaboració pròpia.",
    ]:
        add_p(doc, line, size=11)
    doc.add_page_break()


def _ch1(doc, add_p, add_h, add_table, add_caption):
    add_h(doc, "1. Introducció i contextualització", 1)
    add_p(
        doc,
        "Aquest document és el lliurament 4 de Gestió de Projectes (GEP) i la fita inicial "
        "del Treball de Fi de Grau. Integra, en un sol text, els tres lliuraments previs —"
        "contextualització i abast, planificació temporal, i pressupost i sostenibilitat— "
        "amb totes les correccions del professorat. No substitueix la memòria tècnica del TFG.",
    )
    add_h(doc, "1.1 Introducció i marc acadèmic", 2)
    add_p(
        doc,
        "El treball s’inscriu en el Grau en Enginyeria Informàtica, especialitat Enginyeria "
        "del Software, de la Facultat d’Informàtica de Barcelona (FIB) de la Universitat "
        "Politècnica de Catalunya (UPC). El director és Àlex Barceló i la tutora de GEP és "
        "Paola Pinto. No es desenvolupa en una empresa: el cas d’aplicació és l’associació "
        "estudiantil Telecogresca, entitat sense ànim de lucre vinculada a l’àmbit de la UPC.",
    )
    add_p(
        doc,
        "La normativa de TFG de la FIB fixa, a l’article 24, que el TFG del GEI té 18 ECTS i "
        "una càrrega de 30 hores per crèdit, és a dir 540 hores de dedicació de l’estudiant "
        "(Facultat d’Informàtica de Barcelona, 2024). El professorat de GEP ha recordat que "
        "només s’hi poden comptar les hores de l’autor, que a cada tasca cal identificar el "
        "perfil executat (cap de projecte, analista, programador, tester o redactor) i que "
        "la càrrega inclou reunions, memòria, GEP i defensa. El lliurament 2 declarava 445 h "
        "com a equivalent a 18 ECTS; aquest document ho corregeix a 540 h.",
    )
    add_p(
        doc,
        "La proposta combina tres àmbits que sovint es tracten per separat: la recuperació "
        "augmentada (RAG), el control d’accés per rols (RBAC) i el Model Context Protocol "
        "(MCP) com a interfície entre un model de llenguatge i un servidor de recursos "
        "(Lewis et al., 2020; Sandhu et al., 1996; Anthropic, 2025).",
    )

    add_h(doc, "1.2 Motivació i cas Telecogresca", 2)
    add_p(
        doc,
        "Telecogresca ha acumulat, al llarg dels anys, un corpus operatiu heterogeni: actes "
        "de junta i de seccions, pressupostos, calendaris, preus de foodtrucks i documents "
        "en PDF, DOCX, DOC, ODT i fulls de càlcul. El material viu sobretot a Google Drive "
        "i a bústies de correu. Constitueix la memòria institucional de l’entitat, però la "
        "consulta actual depèn de cerques lexicals poc precises o de «qui ho recorda». Amb "
        "el relleu anual de càrrecs, aquest coneixement es perd.",
    )
    add_p(
        doc,
        "Un assistent RAG permetria preguntes en llenguatge natural amb citació del fitxer "
        "d’origen (Lewis et al., 2020). Sense autorització, però, un índex vectorial únic "
        "exposaria actes de junta a qualsevol membre. En un entorn associatiu universitari "
        "això contradiu la minimització de dades (RGPD, art. 5.1.c) i la necessitat d’un "
        "registre d’activitats (art. 30) (Parlament Europeu i Consell, 2016).",
    )
    add_p(
        doc,
        "El valor afegit del TFG és demostrar que MCP pot ser la frontera d’autorització: "
        "el model és client i aquest sistema és el servidor de recursos. Cada eina autenticada "
        "passa per OAuth 2.1 o un bearer de desenvolupament, resolució d’etiquetes a "
        "PostgreSQL, prefiltre a Qdrant i fila d’auditoria (Hardt, 2012; Anthropic, 2025).",
    )

    add_h(doc, "1.3 Conceptes de l’objecte d’estudi", 2)
    add_p(
        doc,
        "RAG (Retrieval-Augmented Generation). Arquitectura en què el model genera la "
        "resposta a partir de fragments recuperats d’un corpus, no només dels pesos entrenats "
        "(Lewis et al., 2020). En aquest projecte la recuperació és híbrida: vector dens "
        "(text-embedding-3-small) i BM25 local, fusió RRF i rerànquing FlashRank.",
    )
    add_p(
        doc,
        "RBAC (Role-Based Access Control). Els permisos s’assignen a rols, no a usuaris "
        "(Sandhu et al., 1996). El rol es resol a PostgreSQL i es tradueix en etiquetes de "
        "document: junta (sees_all), seccions (carpeta pròpia + totgresca) i restricted "
        "(fail-closed).",
    )
    add_p(
        doc,
        "Prefiltre (INV-1). Tota cerca a Qdrant porta un filtre d’etiquetes abans de "
        "recorrer els vectors. Un conjunt buit denega la crida. No s’admet el postfiltre "
        "ni confiar en el prompt (OWASP Foundation, 2025).",
    )
    add_p(
        doc,
        "MCP (Model Context Protocol). Protocol obert client–servidor per exposar eines a "
        "un model (Anthropic, 2025). Aquí el servidor és un resource server: valida tokens, "
        "no n’emet. En producció el verifier és introspecció OAuth; en local, i només amb "
        "un flag explícit, s’accepta Bearer role:<secció>.",
    )
    add_p(
        doc,
        "Pila híbrida. PostgreSQL 16 guarda registre, text dels fragments, RBAC i auditoria. "
        "Qdrant guarda vectors i un payload d’identificadors (chunk_id, document_id, "
        "chunk_index, tag, source_type), sense text. MinIO guarda els bytes originals i no "
        "s’exposa per MCP.",
    )

    add_h(doc, "1.4 Problema a resoldre", 2)
    add_p(
        doc,
        "El problema no és la manca d’un model de llenguatge, sinó l’absència d’un canal "
        "de consulta eficaç, segur i auditable sobre el corpus de l’associació.",
    )
    add_p(
        doc,
        "D1 — Recuperació ineficaç. La cerca nativa de Drive és lexical: no retorna una "
        "resposta citada ni unifica un full de càlcul amb una acta. El coneixement operatiu "
        "es dilueix amb cada relleu de junta.",
    )
    add_p(
        doc,
        "D2 — Heterogeneïtat i pèrdua de context. El corpus barreja PDF, DOCX, DOC, ODT i "
        "Excel amb capçaleres laterals, cel·les combinades i pestanyes. Un extractor ingenu "
        "indexa revisions esborrades o files sense topologia; el model aleshores confon xifres.",
    )
    add_p(
        doc,
        "D3 — Control d’accés inexistent o a posteriori. Moltes piles RAG filtren després "
        "de recuperar o deleguen la restricció al prompt. Això és insuficient davant fuites "
        "per recuperació (OWASP Foundation, 2025).",
    )
    add_p(
        doc,
        "D4 — Auditoria no atribuïble. No hi ha registre de qui ha preguntat què, quina "
        "resposta s’ha generat i quines crides s’han denegat.",
    )
    add_p(
        doc,
        "L’èxit consisteix a ingerir el corpus, respondre en llenguatge natural amb cites i "
        "garantir que un rol sense concessió no vegi el fragment: per a aquell caller el "
        "document no existeix.",
    )

    add_h(doc, "1.5 Stakeholders", 2)
    add_p(
        doc,
        "El mòdul de gestió de l’abast distingeix qui encarrega el treball, qui l’usarà, "
        "qui se’n beneficia i qui el pot bloquejar o condicionar (Sabaté, 2026a). Aquest "
        "apartat identifica els stakeholders, els classifica, els situa en una matriu "
        "interès–influència (Mendelow, 1991) i en deriva el canal de relació. No es "
        "confonen amb els perfils d’execució del Gantt (PM, SA, DEV, TEST, TW): aquells "
        "els assumeix sempre l’autor. Tampoc no s’imputa cap hora de personal a un "
        "stakeholder que no executi tasques.",
    )

    add_h(doc, "1.5.1 Identificació i classificació", 3)
    add_p(
        doc,
        "Hi ha tres cercles. El cercle acadèmic defineix el marc, valida i avalua. El "
        "cercle associatiu és el cas d’aplicació: Telecogresca no és una empresa client "
        "amb contracte, però sí l’entitat que aporta el corpus, els rols i el criteri de "
        "qui pot llegir què. El cercle tècnic agrupa clients de protocol i proveïdors "
        "d’infraestructura que no decideixen l’abast, però el poden aturar (una quota "
        "d’API, una revocació d’OAuth o un canvi de SDK).",
    )
    add_p(
        doc,
        "Cercle acadèmic. L’autor és alhora sponsor intern, cap de projecte i únic "
        "executor: dissenya, implementa, prova i documenta, i a cada tasca assumeix un "
        "perfil. El director (Àlex Barceló) és el validador d’abast, metodologia i "
        "qualitat tècnica; intervé a T5, T6 i T8 i no suma hores al CPA. La tutora de GEP "
        "(Paola Pinto) avalua els lliuraments de gestió i no intervé en el desenvolupament. "
        "El tribunal del TFG té poca relació durant GEP i molta influència a la defensa. "
        "La FIB, via l’article 24 de la normativa de TFG, fixa les 540 h i el calendari "
        "de dipòsit i lectura (Facultat d’Informàtica de Barcelona, 2024).",
    )
    add_p(
        doc,
        "Cercle associatiu. La junta és el client funcional i l’usuària privilegiada: "
        "necessita consultar tot el corpus (sees_all) sense filtrar actes a un membre de "
        "secció, i es beneficia de decidir amb memòria institucional. Els caps i membres "
        "de secció —les carpetes de primer nivell del corpus, per exemple catering o "
        "propaganda— són usuaris: llegeixen la carpeta pròpia i les actes de totgresca, "
        "mai la resta de junta. L’administrador RBAC (durant el TFG, l’autor; a la vida "
        "útil, un càrrec de junta) assigna rols i etiquetes a PostgreSQL sense reindexar. "
        "Les properes juntes són usuàries futures: el relleu anual és precisament el "
        "motiu del sistema. Els membres sense càrrec i el públic del festival se’n "
        "beneficien de manera indirecta (menys errors operatius, menys fuites), però no "
        "són usuaris de l’assistent.",
    )
    add_p(
        doc,
        "Cercle tècnic. L’amfitrió MCP (Cursor, Claude o l’script ask.py) és un client "
        "de protocol: invoca eines amb un bearer i no ha de veure Qdrant ni MinIO. OpenAI "
        "subministra embeddings i generació; Google allotja el corpus a Drive. Cap dels "
        "dos és stakeholder de decisió: són dependències. Un proveïdor d’identitat "
        "(Keycloak) es documenta com a peça de producció i queda fora de l’abast local.",
    )
    add_table(
        doc,
        ["Stakeholder", "Cercle", "Paper", "Usa el sistema?", "Imputa hores?"],
        [
            ["Martí Constans (autor)", "Acadèmic", "Executor i cap de projecte", "Sí (desenvolupament i demo)", "Sí (les 540 h)"],
            ["Àlex Barceló (director)", "Acadèmic", "Validador d’abast i rigor", "Demo a T5/T6/T8", "No"],
            ["Paola Pinto (tutora GEP)", "Acadèmic", "Avaluadora de gestió", "No", "No"],
            ["Tribunal del TFG", "Acadèmic", "Avaluador final", "No", "No"],
            ["FIB / normativa TFG", "Acadèmic", "Marc (18 ECTS, 540 h)", "No", "No"],
            ["Junta de Telecogresca", "Associatiu", "Client funcional i usuària privilegiada", "Sí (sees_all)", "No"],
            ["Caps i membres de secció", "Associatiu", "Usuaris restringits", "Sí (tag propi + totgresca)", "No"],
            ["Properes juntes (relleu)", "Associatiu", "Usuàries futures", "Sí, a la vida útil", "No"],
            ["Membres sense càrrec / públic", "Associatiu", "Beneficiaris indirectes", "No", "No"],
            ["Administrador RBAC", "Associatiu", "Operador de grants", "Sí (PostgreSQL, no el xat)", "No (fora del Gantt)"],
            ["Amfitrió MCP", "Tècnic", "Client de protocol", "Invoca eines", "No"],
            ["OpenAI", "Tècnic", "Proveïdor d’API", "No", "No (partida CG)"],
            ["Google Drive", "Tècnic", "Amfitrió del corpus", "No", "No"],
        ],
    )
    add_caption(doc, "Taula 1. Identificació i classificació dels stakeholders. Elaboració pròpia.")

    add_h(doc, "1.5.2 Matriu interès–influència", 3)
    add_p(
        doc,
        "La matriu de Mendelow (1991) situa cada stakeholder segons l’interès que té en "
        "el resultat i la influència que pot exercir sobre l’abast, el calendari o la "
        "qualitat. Serveix per no tractar tothom igual: qui té molta influència i poc "
        "interès cal informar-lo; qui té interès i poca influència, cal escoltar-lo "
        "sense cedir-li el camí crític.",
    )
    add_table(
        doc,
        ["Quadrat", "Stakeholders", "Estratègia"],
        [
            [
                "Gestió estreta (interès alt, influència alta)",
                "Autor; director; junta",
                "T5 quinzenals, demo fail-closed i acord explícit de grants. Qualsevol canvi d’abast passa per aquí.",
            ],
            [
                "Mantenir satisfets (interès baix, influència alta)",
                "Tutora GEP; tribunal; FIB; OpenAI; Google Drive",
                "Lliuraments formals, normativa de 540 h i plans B1/B2 si falla un proveïdor. No se’ls demana product backlog.",
            ],
            [
                "Informar i escoltar (interès alt, influència baixa)",
                "Membres de secció; properes juntes; administrador RBAC",
                "El model d’etiquetes (carpeta + totgresca) ja recull la seva necessitat. Un grant mal posat es corregeix a PostgreSQL, no reindexant.",
            ],
            [
                "Seguiment mínim (interès baix, influència baixa)",
                "Membres sense càrrec; públic del festival; amfitrió MCP com a peça",
                "No són canal de requisits. L’amfitrió es tracta com a client de protocol, no com a decisor.",
            ],
        ],
    )
    add_caption(doc, "Taula 2. Matriu interès–influència (Mendelow, 1991). Elaboració pròpia.")
    add_p(
        doc,
        "Tres tensions concretes. Primera: la junta vol veure-ho tot i les seccions no "
        "han de veure la junta; si es cedeix a «fes-ho més simple i que tothom llegeixi "
        "tot», es trenca D3 i el RGPD. Segona: el director pot demanar més rigor "
        "experimental (T22) just quan T19 encara no tanca; el pla B4 gasta holgura de "
        "T20, no el camí crític, tret que T22 baixi del 70 % de cites. Tercera: OpenAI i "
        "Drive tenen influència alta i interès nul —una quota o una caducitat d’OAuth "
        "aturen T13 o T18— i per això existeixen B1 (corpus local) i el mode de prova "
        "sense xarxa (RF-15).",
    )

    add_h(doc, "1.5.3 Expectatives i canal de relació", 3)
    add_p(
        doc,
        "La Taula 3 tanca el que cada stakeholder espera, què hi guanya i per on es "
        "gestiona la relació. El canal no és simètric: amb el director i la tutora hi ha "
        "calendaris formals; amb la junta, el criteri de grants i les demos T5/T6; amb "
        "les seccions, el comportament del prefiltre, que les fa invisibles l’una a "
        "l’altra.",
    )
    add_table(
        doc,
        ["Stakeholder", "Expectativa principal", "Benefici si el TFG reïx", "Canal / decisió"],
        [
            ["Autor", "TFG defensable, 540 h tancades, invariants comprovables", "Competència ES + producte demoable", "Gantt, pytest, T5 amb ell mateix com a PM"],
            ["Director", "Abast tancat, rigor i demo fail-closed", "Treball avaluable tècnicament", "T5, T6, T8; pot activar B2/B3/B4"],
            ["Tutora GEP", "Document de gestió complet i corregit", "Lliurament 4 apte", "Rúbrica i retorns L1–L3"],
            ["Tribunal", "Memòria i defensa coherents amb el que hi ha", "Nota del TFG", "Dipòsit 16/01 i lectura 28/01"],
            ["Junta", "Preguntar en LN sense filtrar actes de junta", "Memòria institucional i menys hores de cerca", "Acord de sees_all; demo T6"],
            ["Seccions", "Veure el propi material i totgresca, res més", "Consulta útil sense exposar la junta", "Etiqueta de carpeta; test RBAC"],
            ["Properes juntes", "Un sistema operable després del relleu", "No redescobrir el Drive cada any", "Manual d’operació (compromís 7.1)"],
            ["Admin. RBAC", "Canviar un grant sense reembedir", "Operació barata al relleu", "PostgreSQL; RF-14"],
            ["Amfitrió MCP", "Eines estables i 401 si no hi ha token", "Client intercanviable", "Catàleg MCP; no veu MinIO"],
            ["OpenAI / Drive", "Ús dins de quota i permisos", "Cap (proveïdors)", "B1, RF-15, saldo 5 €"],
        ],
    )
    add_caption(doc, "Taula 3. Expectatives, beneficis i canal de relació. Elaboració pròpia.")
    add_p(
        doc,
        "Criteri de tancament d’aquest apartat: un canvi demanat per un stakeholder del "
        "quadrat «informar i escoltar» no entra al Gantt si desplaça T19 o T21; un canvi "
        "del quadrat «gestió estreta» sí que pot entrar, i aleshores es reestima a la "
        "mateixa T5. Això evita que el corpus o una secció concreta converteixin el TFG "
        "en un servei d’explotació.",
    )


def _ch2(doc, add_p, add_h, add_table, add_caption):
    add_h(doc, "2. Justificació de l’alternativa de resolució escollida", 1)
    add_p(
        doc,
        "Cal decidir si s’adapta un producte existent o es dissenya una solució nova. "
        "S’avaluen quatre alternatives amb els cinc criteris que el cas fa innegociables: "
        "consulta en llenguatge natural amb cites, RBAC fail-closed abans de la cerca, "
        "privacitat (el corpus no surt a un SaaS), auditabilitat atribuïble i cost/"
        "complexitat assumible per un sol estudiant (Sabaté, 2026a).",
    )
    add_h(doc, "2.1 Solucions existents", 2)
    add_p(
        doc,
        "Cerca nativa de Google Drive. No requereix desenvolupament i ja té ACL per fitxer. "
        "No permet preguntes en llenguatge natural, no unifica el correu, no modela el rol "
        "«secció + totgresca» i no deixa una auditoria de pregunta i resposta.",
    )
    add_p(
        doc,
        "Assistents RAG comercials (ChatGPT Enterprise, Claude Projects). Generen amb alta "
        "qualitat, però exigeixen pujar el corpus a un tercer, tenen llicència per seient i "
        "el filtratge és opac. Incompatible amb actes i fulls que poden contenir "
        "identificadors, i amb el pressupost d’una associació estudiantil.",
    )
    add_p(
        doc,
        "Frameworks (LangChain, LlamaIndex). Acceleren el RAG i tenen connectors, però el "
        "control d’accés fail-closed i l’auditoria no venen de sèrie. Implementar-los "
        "equival, a la pràctica, a construir la frontera que aquest TFG situa a MCP.",
    )
    add_p(
        doc,
        "Pila pròpia + MCP. Reutilitza components oberts (PostgreSQL, Qdrant, MinIO, SDK "
        "MCP) i n’inventa la composició: prefiltre, payload opac, grants a PostgreSQL i "
        "eines autoritzades. És l’única opció que compleix els cinc criteris sense cedir "
        "el corpus.",
    )
    add_h(doc, "2.2 Comparació amb criteris comuns", 2)
    add_p(doc, "La Taula 4 resumeix la comparació. «No» vol dir que l’alternativa no compleix el criteri sense un desenvolupament equivalent al d’aquest TFG.")
    add_table(
        doc,
        ["Criteri", "Drive natiu", "RAG comercial", "LangChain / LlamaIndex", "Pila pròpia + MCP"],
        [
            ["Pregunta en LN + cites", "No", "Sí", "Sí, si s’implementa", "Sí"],
            ["RBAC prefiltre (INV-1)", "No (ACL de fitxer)", "Opac / postfiltre", "No per defecte", "Sí"],
            ["Dades a infraestructura pròpia", "No (Google)", "No (proveïdor)", "Opcional", "Sí"],
            ["Auditoria pregunta/resposta", "No", "Parcial i tancada", "Cal construir-la", "Sí"],
            ["Cost llicència 8 mesos", "0 €", "Alt (Enterprise)", "0 € (OSS)", "API + Cursor (~165 €)"],
            ["Control del filtratge", "Aliè", "Aliè", "A càrrec de l’autor", "Dissenyat i comprovable"],
            ["Idoneïtat Telecogresca", "Insuficient", "Descartada (PII/cost)", "Base incompleta", "Escollida"],
        ],
    )
    add_caption(doc, "Taula 4. Comparació d’alternatives amb criteris comuns. Elaboració pròpia.")
    add_p(
        doc,
        "Les restriccions que descarten les altres opcions són tres i explícites: (1) el "
        "corpus no pot sortir a un SaaS; (2) el filtre ha de ser prefiltre a Qdrant, no una "
        "instrucció al model; (3) cada crida ha de deixar una fila d’auditoria amb subjecte, "
        "eina, etiquetes, pregunta i resposta. Per tant no s’adapta un producte tancat: es "
        "dissenya una arquitectura nova sobre peces obertes.",
    )
    add_h(doc, "2.3 Anàlisi de l’alternativa escollida", 2)
    add_p(
        doc,
        "L’anàlisi següent no és una DAFO de l’associació Telecogresca —error que el "
        "lliurament 1 va comminar a evitar—, sinó de l’alternativa d’enginyeria. Les "
        "debilitats i amenaces es desenvolupen com a riscos a l’apartat 3.4 i com a plans B "
        "a l’apartat 5.5.",
    )
    add_table(
        doc,
        ["Eix", "Factor de l’alternativa"],
        [
            ["Fortalesa", "Prefiltre a Qdrant, text a PostgreSQL, payload opac, auditoria i frontera MCP comprovables amb pytest."],
            ["Debilitat", "Tres magatzems a sincronitzar i un sol executor: més punts de fallada i calendari sensible."],
            ["Oportunitat", "Cas real, protocol emergent (MCP) i possible reús en altres entitats estudiantils."],
            ["Amenaça", "Canvis d’API (Drive, OpenAI, SDK MCP) i formats heretats inconsistents."],
        ],
    )
    add_caption(doc, "Taula 5. Anàlisi de l’alternativa d’enginyeria (no de l’entitat). Elaboració pròpia.")


def _ch3(doc, add_p, add_h, add_table, add_caption):
    add_h(doc, "3. Abast del projecte", 1)
    add_h(doc, "3.1 Objectiu general i objectius específics", 2)
    add_p(
        doc,
        "Objectiu general. Dissenyar, implementar i avaluar un assistent RAG segur per al "
        "corpus de Telecogresca de manera que tota consulta d’un model passi per un servidor "
        "MCP que aplica RBAC, prefiltre a Qdrant i auditoria.",
    )
    add_p(doc, "OE-1. Definir i implementar una arquitectura híbrida que separi dades relacionals (PostgreSQL), cerca vectorial (Qdrant) i objectes en brut (MinIO), amb invariants documentades (INV-1, payload opac, ordre de writes).")
    add_p(doc, "OE-2. Desenvolupar un servidor MCP que actuï com a resource server i exposi eines de cerca, pregunta i lectura de fragment, totes autoritzades per crida.")
    add_p(doc, "OE-3. Implementar un procés d’ingesta des de Google Drive capaç de tractar PDF, DOCX, DOC, ODT i fulls de càlcul, conservant el localitzador de secció o pestanya.")
    add_p(doc, "OE-4. Dissenyar un model d’etiquetes fail-closed: restricted per defecte, totgresca detectable tot i la variació de camí, junta amb sees_all, seccions amb carpeta pròpia + totgresca.")
    add_p(doc, "OE-5. Validar el sistema amb proves automàtiques d’integració i de seguretat que demostrin el prefiltre i el re-check a PostgreSQL.")
    add_p(doc, "OE-6. Explorar la integració del correu i la redacció de PII (DNI). El connector de correu és el primer candidat a reducció d’abast (pla B3).")

    add_h(doc, "3.2 Requisits i criteris de verificació", 2)
    add_p(
        doc,
        "El retorn del lliurament 1 demanava requisits verificables i traçabilitat cap a "
        "proves. La Taula 6 ho recull. Un objectiu es considera assolit si totes les files "
        "vinculades tenen evidència al repositori (test, log o sessió de l’eina MCP).",
    )
    add_table(
        doc,
        ["Req.", "Enunciat", "Com es comprova", "Criteri d’acceptació", "OE"],
        [
            ["RF-01/02", "Descobriment i descàrrega Drive", "Script d’ingesta sobre TFG/TELECOGRESCA-RAG", "Manifest amb tots els fitxers suportats", "OE-3"],
            ["RF-03/04", "Extracció amb localitzador", "Revisió de extracted/*.json", "Blocs amb fitxer/secció; .doc sense revisions", "OE-3"],
            ["RF-05", "Manifest local", "Directori data/ingestion_test", "Ingesta separable de la càrrega", "OE-3"],
            ["RF-06/07", "Persistència idempotent", "Segona càrrega sense --force", "0 files noves si el hash coincideix", "OE-1"],
            ["RF-08", "Etiqueta fail-closed", "test_classify + --reclassify", "TOTGRESQUES → totgresca; desconegut → restricted", "OE-4"],
            ["RF-09/10", "Eines MCP autoritzades", "ask.py amb Bearer role:<secció>", "401 sense token; denegació si no hi ha grant", "OE-2"],
            ["RF-11", "Prefiltre Qdrant", "Cerca amb tag_filter buit", "INV-1: cap search sense filtre", "OE-2"],
            ["RF-12", "Text des de PostgreSQL", "get_document_chunk", "Payload Qdrant sense text", "OE-1"],
            ["RF-13", "Auditoria", "SELECT darrer audit_logs", "query_text, response_text, tags, conversation_id", "OE-2"],
            ["RF-14", "Canvi de grants", "UPDATE role_permissions", "Sense reembedir", "OE-4"],
            ["RF-15", "Mode de prova", "Embedder deterministic-sha256", "Pipeline sense xarxa", "OE-5"],
            ["RNF-01", "Fail-closed", "pytest de política RBAC", "Rol sense tags no arriba a Qdrant", "OE-5"],
            ["RNF-02", "Payload opac", "Inspecció d’un punt", "Només identificadors i tag", "OE-1"],
            ["RNF-03", "MinIO no exposat", "Catàleg MCP", "Cap recurs blob", "OE-2"],
            ["RNF-04", "Rendiment filtre", "Consulta sobre ~9.500 chunks", "Eina < 15 s en local", "OE-5"],
            ["RNF-05", "Integritat SHA-256", "Loader", "Hash del brut = registre", "OE-1"],
            ["RNF-06/07", "Reproduïble", "docker compose + pytest", "Serveis up; tests verds", "OE-5"],
        ],
    )
    add_caption(doc, "Taula 6. Requisits, verificació i traçabilitat cap als OE. Elaboració pròpia.")

    add_h(doc, "3.3 Fora d’abast", 2)
    add_p(
        doc,
        "Queden fora: interfície web de xat, OCR de documents escanejats, reconciliació "
        "automàtica d’esborrats a Drive, emissió pròpia de tokens OAuth (Keycloak es "
        "documenta; en local es fan servir bearers role:<secció> només en desenvolupament) "
        "i l’operació 24×7 en producció. El connector de correu (T20) és d’abast ple, però "
        "és el primer element que es talla si s’activa B3.",
    )

    add_h(doc, "3.4 Obstacles i riscos", 2)
    add_p(
        doc,
        "La Taula 7 recull els riscos del lliurament 1. A l’apartat 5.6 cada un té pla B, "
        "moment d’activació i efecte sobre el Gantt. No s’han afegit riscos nous: R-05 "
        "agrupa incompatibilitat de SDK MCP i límit de payload de Qdrant.",
    )
    add_table(
        doc,
        ["Id", "Obstacle", "P", "I", "Mitigació preventiva"],
        [
            ["R-01", "Quotes o fallada OAuth/Drive", "Alta", "Mitjà", "Corpus local + manifest"],
            ["R-02", "Formats heretats i fulls irregulars", "Alta", "Alt", "Extractors propis i joc real"],
            ["R-03", "Inconsistència PG / Qdrant / MinIO", "Mitjana", "Alt", "Ordre de writes i --force"],
            ["R-04", "Qualitat RAG (noms, taules)", "Mitjana", "Alt", "Híbrid BM25 + FlashRank"],
            ["R-05", "Canvi de SDK MCP o límit Qdrant", "Mitjana", "Mitjà", "Pin de versions; lots de 100"],
            ["R-06", "Calendari d’un sol desenvolupador", "Alta", "Alt", "MVP (B2+B3) i 540 h dimensionades"],
        ],
    )
    add_caption(doc, "Taula 7. Riscos d’abast (P = probabilitat, I = impacte). Elaboració pròpia.")


def _ch4(doc, add_p, add_h, add_table, add_caption):
    add_h(doc, "4. Metodologia i rigor", 1)
    add_p(
        doc,
        "Aquest capítol descriu com s’executa el projecte i com es valida que s’assoleixen "
        "els objectius, en relació amb el que s’ha treballat a Enginyeria del Software i a GEP.",
    )
    add_h(doc, "4.1 Metodologia de treball", 2)
    add_p(
        doc,
        "S’adopta una programació predictiva —EDT, precedències final–inici, Gantt i PERT "
        "(Project Management Institute, 2021; Rodríguez, García i Lamarca, 2007; Sabaté, "
        "2026c)— combinada amb un Kanban d’un sol desenvolupador sobre GitHub Projects, "
        "amb iteracions de dues setmanes a l’estil Scrum (Schwaber i Sutherland, 2020). "
        "No hi ha daily d’equip: l’autor és l’únic executor. El ritual que es conserva és "
        "el sprint de catorze dies, la T5 amb el director com a review i la retrospectiva "
        "breu (què bloqueja el camí crític).",
    )
    add_p(
        doc,
        "El tauler té quatre columnes: Pendent, En curs, En revisió i Fet. Una targeta "
        "només passa a Fet si el codi és a main i, quan la tasca toca una invariant, el "
        "pytest corresponent és verd. Cada increment vertical ha d’incloure lògica i prova: "
        "no es considera tancada una eina MCP sense un test que demostri la denegació "
        "fail-closed. El Product Backlog són les tasques T1–T23; el Sprint Backlog és el "
        "subconjunt de la Taula 11.",
    )
    add_p(
        doc,
        "Aquesta combinació s’escull perquè el TFG té dates de dipòsit i lectura rígides "
        "(16 i 28 de gener de 2027) i, alhora, un risc tècnic alt a T19–T21. El Gantt dóna "
        "la data límit; el Kanban dóna la visibilitat setmanal; el sprint dóna el ritme de "
        "la T5. No s’aplica Scrum «de llibre»: no hi ha Product Owner ni Scrum Master "
        "diferents de l’autor, ni planning poker.",
    )
    add_h(doc, "4.2 Gestió del codi", 2)
    add_p(
        doc,
        "El repositori és telecogrescalab-secure-rag a GitHub. El flux és de branques de "
        "funcionalitat (feature/ingest-xlsx, feature/mcp-rbac, etc.) que s’integren a main "
        "amb Pull Request. No s’empra Gitflow complet: amb un sol desenvolupador, una "
        "branca develop estable afegiria cerimònia sense benefici. Les claus viuen a .env, "
        "gitignorat; .env.example documenta les variables. Docker Compose aixeca PostgreSQL "
        "16, Qdrant v1.15.4 i MinIO. Les versions de dependències es pinnen al "
        "requirements.txt del backend.",
    )
    add_p(
        doc,
        "La documentació de disseny (docs/rag_architecture.md, docs/mcp_architecture.md) "
        "es manté al mateix repositori que el codi. Això evita que la memòria i el sistema "
        "divergeixin: si canvia una invariant, es canvia el document i el test a la "
        "mateixa PR.",
    )
    add_h(doc, "4.3 Validació, mètriques i documentació de proves", 2)
    add_p(
        doc,
        "Les proves s’executen amb pytest. Hi ha tests de política RBAC (àmbit i prefiltre), "
        "de bearers locals, de conversa, de classificació d’etiquetes i d’integració del "
        "loader (quan Postgres és accessible). El resultat es documenta al repositori: un "
        "criteri de la Taula 6 és verd si el test corresponent passa; si no és automatitzable "
        "(per exemple el temps < 15 s), es deixa una nota a la memòria amb la mesura.",
    )
    add_p(
        doc,
        "Mètriques de seguiment, revisades a cada T5: (i) ΔH del camí crític; (ii) percentatge "
        "completat de T19 i T21; (iii) percentatge del joc T22 amb cita de fitxer correcta; "
        "(iv) indicadors econòmics de l’apartat 6.6. Criteri d’acceptació d’un OE: totes les "
        "files de la Taula 6 d’aquell OE en verd. Si un OE queda amb files grogues a la fita "
        "de seguiment (T6), s’activa el pla B corresponent abans de tancar T7.",
    )


def _ch5(doc, add_p, add_h, add_table, add_caption, gantt):
    add_h(doc, "5. Planificació temporal", 1)
    add_p(
        doc,
        "Aquest capítol correspon al lliurament 2, corregit: 540 h, T5 coherent, rols i "
        "materials explícits, Gantt alineat amb la taula, PERT visible i plans B traçats "
        "als riscos del lliurament 1.",
    )
    add_h(doc, "5.1 Dades globals i dedicació de 540 hores", 2)
    add_p(
        doc,
        "El període va del 23 de juny de 2026 al 28 de gener de 2027. El ritme continuat "
        "comença l’1 de setembre. La memòria es diposita el 16 de gener i la lectura es "
        "preveu el 28 de gener. Les 540 h s’absorbeixen així: 120 h d’estiu (4 h × 3 dies × "
        "10 setmanes), 388 h de curs (4 h/dia × 97 dies laborables), 16 h de Nadal i 16 h "
        "de la setmana de defensa. Els festius 11/09, 12/10, 1/11, 6/12, 8/12 i el pont de "
        "Reis no compten com a laborables. Una barra del Gantt de N dies equival a 4N hores.",
    )
    add_table(
        doc,
        ["Paràmetre", "Valor"],
        [
            ["Inici / ritme continuat", "23/06/2026 · 01/09/2026"],
            ["Dipòsit / lectura", "16/01/2027 · 28/01/2027"],
            ["Dedicació", "540 h (18 ECTS × 30 h, art. 24 FIB)"],
            ["Estiu + curs + Nadal + defensa", "120 + 388 + 16 + 16 = 540 h"],
            ["Recurs humà", "Un sol estudiant; perfil per tasca (Taula 10)"],
        ],
    )
    add_caption(doc, "Taula 8. Calendari i absorció de les 540 h. Elaboració pròpia.")

    add_h(doc, "5.2 Recursos humans i materials", 2)
    add_p(
        doc,
        "Recursos humans. Només l’autor executa. A cada tasca assumeix un perfil: cap de "
        "projecte (PM, T1–T6), arquitecte/analista (SA, T9–T11), desenvolupador (DEV, "
        "T12–T21), tester (TEST, T22–T23) o redactor tècnic (TW, T7–T8). El director "
        "participa a T5, T6 i T8 com a validador, sense hores de personal.",
    )
    add_p(
        doc,
        "Recursos materials. Portàtil i monitor ja en propietat (1.500 € + 300 € de valor, "
        "només s’amortitza la fracció d’ús). Electricitat i fibra domèstiques. Docker "
        "Desktop. Git/GitHub. Python 3.11+, pytest, pdfplumber, openpyxl, olefile, tiktoken, "
        "FlashRank. PostgreSQL 16, Qdrant v1.15.4 i MinIO en contenidors (llicència lliure). "
        "API d’OpenAI (text-embedding-3-small i gpt-4o-mini), saldo inicial 5 €. API de "
        "Google Drive sobre el compte de l’autor. Subscripció Cursor Prèmium (20 €/mes). "
        "Zotero. Corpus Drive TFG/TELECOGRESCA-RAG. No es compra maquinari nou.",
    )

    add_h(doc, "5.3 Descripció de les tasques", 2)
    add_p(
        doc,
        "Les activitats es descriuen a nivell de tasca, no de fase, com exigeix el retorn "
        "del lliurament 2. Cada subapartat indica hores, perfil de l’autor, precedència "
        "final–inici, materials i resultat esperat. Les tasques ja executades (T1–T4, T9–T18 "
        "en gran part) es descriuen en passat; la resta, en futur.",
    )

    add_h(doc, "T1. Context i abast", 3)
    add_p(doc, "16 h · perfil PM · precedència: cap · materials: normativa FIB, mòdul 2.2, repositori.")
    add_p(doc, "Redacció de la contextualització, objectius, alternatives i obstacles del lliurament 1. El retorn del professorat va exigir criteris comuns a la comparació, requisits verificables i una DAFO de l’alternativa d’enginyeria, no de Telecogresca. Aquestes revisions s’han reincorporat als capítols 2 i 3 d’aquest document.")

    add_h(doc, "T2. Planificació temporal", 3)
    add_p(doc, "12 h · perfil PM · T1 < T2 · materials: mòdul 2.3, apunts de PERT.")
    add_p(doc, "EDT, estimacions, Gantt i PERT. El lliurament 2 declarava 445 h com a 18 ECTS; es corregeix a 540 h (art. 24). També es corregeix T5: 16 reunions × 1,25 h = 20 h, amb punts visibles al calendari. El Gantt i la taula de tasques comparteixen els mateixos codis.")

    add_h(doc, "T3. Pressupost i sostenibilitat", 3)
    add_p(doc, "14 h · perfil PM · T2 < T3 · materials: mòduls 2.4 i 2.6, BOE 2025, Eurostat.")
    add_p(doc, "CPA per tasca, CG, amortització, contingència del 15 % i reserva només per als riscos que gasten diners. L’informe de sostenibilitat recull l’autoavaluació EDINSOST (~300 paraules) i les tres dimensions, cadascuna amb projecte posat en producció i vida útil.")

    add_h(doc, "T4. Integració de la fita inicial", 3)
    add_p(doc, "24 h · perfil PM · T3 < T4 · materials: retorns L1–L3 i rúbrica del lliurament 4.")
    add_p(doc, "Aquest document. Integra T1–T3 en un sol text, aplica totes les correccions i respecta el límit de 30 fulls de contingut (sense portada, índex ni bibliografia). Format editable (.docx / .odt) per pujar a Drive.")

    add_h(doc, "T5. Reunions de seguiment", 3)
    add_p(doc, "20 h · perfil PM · concurrent amb T7 i el desenvolupament · materials: calendari del director.")
    add_p(doc, "Setze sessions de 1,25 h (16 × 1,25 = 20 h). Calendari: 3 a l’estiu (juliol, agost i tancament d’agost), 8 de quinzenals de l’1 de setembre al 21 de desembre (una per sprint S1–S8) i 5 al gener (setmanals a S9 i tancament). Això corregeix la incoherència del lliurament 2 (12 × 1,25 ≠ 16 h i un Gantt sense 12 punts). A cada sessió es revisen ΔH del camí crític i els indicadors de l’apartat 6.6.")

    add_h(doc, "T6. Fita de seguiment del TFG", 3)
    add_p(doc, "12 h · perfil PM · T19, T21 < T6 · materials: Racó FIB, demo local.")
    add_p(doc, "Informe d’estat, demostració de l’eina MCP amb un rol restringit i un de junta, i replanificació si el camí crític s’ha desviat. És el punt on es decideix si s’activen B2+B3 de manera definitiva.")

    add_h(doc, "T7. Redacció de la memòria", 3)
    add_p(doc, "90 h · perfil TW · arrenca amb T1; es tanca després de T22 i T23 · materials: Zotero, plantilla FIB.")
    add_p(doc, "Documentació tècnica i acadèmica concurrent des de S1. El mòdul 2.3 admet mòduls de més de 50 h si la feina és homogènia (Sabaté, 2026c): la memòria ho és. Inclou arquitectura, experiments, discussió i conclusions. No es confon amb aquest lliurament de GEP.")

    add_h(doc, "T8. Preparació i defensa", 3)
    add_p(doc, "28 h · perfil TW · T7 < T8 · materials: aula, diapositives.")
    add_p(doc, "Guions, assaig cronometrat i lectura prevista el 28 de gener de 2027. Les 16 h de la darrera setmana (S10) més 12 h de preparació prèvia cobreixen assaig i recull de preguntes del director.")

    add_h(doc, "T9. Requisits i arquitectura de referència", 3)
    add_p(doc, "22 h · perfil SA · precedència: cap (S0) · materials: docs MCP, Qdrant i PostgreSQL.")
    add_p(doc, "Actors, invariant INV-1, pila PostgreSQL + Qdrant + MinIO + MCP i decisió de payload opac. El resultat és el document d’arquitectura i l’esquema conceptual que T11 concreta en SQL.")

    add_h(doc, "T10. Estat de l’art RAG, RBAC i MCP", 3)
    add_p(doc, "20 h · perfil SA · concurrent amb T9 i T7 · materials: Lewis et al. (2020), Sandhu et al. (1996), Anthropic (2025).")
    add_p(doc, "Lectura i fitxes. No és un estat de l’art exhaustiu de tots els LLM: es limita als tres eixos del TFG. Es pot congelar (B7) si el calendari lectiu pressiona T19–T21; aleshores la memòria n’hereta les fitxes ja fetes.")

    add_h(doc, "T11. Disseny de l’esquema i de les invariants", 3)
    add_p(doc, "20 h · perfil SA · T9 < T11 · materials: PostgreSQL 16, Qdrant.")
    add_p(doc, "SQL de registre, chunks, role_permissions, audit_logs; payload Qdrant (chunk_id, document_id, chunk_index, tag, source_type); claus de MinIO; ordre de writes. Qualsevol canvi posterior de grants no ha de reembedir.")

    add_h(doc, "T12. Infraestructura local", 3)
    add_p(doc, "16 h · perfil DEV · T11 < T12 · materials: Docker Compose, .env.example.")
    add_p(doc, "Aixecar PostgreSQL, Qdrant i MinIO, aplicar migracions i comprovar salut. Criteri de tancament: docker compose ps verd i un pytest mínim que parli amb Postgres.")

    add_h(doc, "T13. Ingesta de Google Drive", 3)
    add_p(doc, "24 h · perfil DEV · T12 < T13 · materials: API Drive, OAuth del compte de l’autor.")
    add_p(doc, "Descobriment de TFG/TELECOGRESCA-RAG, descàrrega o exportació i manifest local. El pla B1 (corpus ja baixat) fa que una caiguda posterior de Drive no aturi T14–T17.")

    add_h(doc, "T14. Extracció PDF, DOC, DOCX i ODT", 3)
    add_p(doc, "22 h · perfil DEV · T13 < T14 · materials: pdfplumber, olefile, filtres d’Office.")
    add_p(doc, "Blocs de text amb localitzador de secció. S’ignoren revisions esborrades dels .doc. El resultat és extracted/*.json separable de la càrrega.")

    add_h(doc, "T15. Extracció de fulls de càlcul i redacció de DNI", 3)
    add_p(doc, "16 h · perfil DEV · T14 < T15 · materials: openpyxl, xlrd.")
    add_p(doc, "Capçaleres laterals i combinades, resum per pestanya, una fila per fragment i substitució de patrons de DNI per [DNI_REDACTAT]. És el punt on el corpus real de Telecogresca (preus, calendari, SuperSpreadsheet) deixa de ser un Excel «pla».")

    add_h(doc, "T16. Fragmentació i prefix de metadades", 3)
    add_p(doc, "14 h · perfil DEV · T15 < T16 · materials: tiktoken.")
    add_p(doc, "Finestres de 256 tokens amb solapament de 24. Cada chunk porta prefix de fitxer, secció o pestanya. Una fila de full no es parteix entre dos chunks.")

    add_h(doc, "T17. Càrrega idempotent", 3)
    add_p(doc, "22 h · perfil DEV · T16 < T17 · materials: MinIO, psycopg, client Qdrant.")
    add_p(doc, "Ordre MinIO → PostgreSQL → Qdrant; lots de 100 punts; hash SHA-256. Una segona càrrega sense --force no crea files noves si el hash coincideix. Evita R-03.")

    add_h(doc, "T18. Cerca híbrida i rerànquing", 3)
    add_p(doc, "20 h · perfil DEV · T17 < T18 · materials: text-embedding-3-small, BM25 local, FlashRank.")
    add_p(doc, "Vectors named dense (1536, cosine) i bm25 (hash CRC-32). Fusió RRF top-50 i rerànquing FlashRank top-10. El text es llegeix sempre de PostgreSQL, no del payload.")

    add_h(doc, "T19. Frontera MCP i RBAC", 3)
    add_p(doc, "32 h · perfil DEV · T18 < T19 · materials: SDK MCP, esquema de grants.")
    add_p(doc, "Servidor com a resource server: verifier OAuth o, en local i amb flag explícit, Bearer role:<secció>. Resolució d’etiquetes, prefiltre a Qdrant, re-check a PostgreSQL i fila d’auditoria. És la tasca de més risc del camí crític: està sobreestimada (~1,5) i té el pla B2 (tancar OAuth i deixar el bearer documentat).")

    add_h(doc, "T20. Connector de correu", 3)
    add_p(doc, "26 h · perfil DEV · T19 < T20; pot solapar T21 · materials: Gmail API / IMAP.")
    add_p(doc, "Ingesta de fils, neteja de citacions i etiquetatge. Holgura de 22 h al PERT. Primer candidat a reducció d’abast (B3): si s’activa, el producte mínim (Drive + RAG + ask MCP) es conserva i T20 passa a treball futur.")

    add_h(doc, "T21. Eina MCP de recuperació", 3)
    add_p(doc, "24 h · perfil DEV · T19 < T21 · materials: eines search/ask/get_chunk.")
    add_p(doc, "Pregunta en llenguatge natural, cites de fitxer, fil de conversa (re-escriptura + chunks fixats) i denegació fail-closed. Sense T21 no hi ha demo de T6 ni joc de T22.")

    add_h(doc, "T22. Avaluació qualitativa del RAG", 3)
    add_p(doc, "24 h · perfil TEST · T18, T21 < T22 · materials: joc de consultes del corpus real.")
    add_p(doc, "Preguntes d’entitats, llistes, actes i casos RBAC (junta vs secció). Criteri: percentatge de respostes amb cita de fitxer correcta. Si queda per sota del 70 %, s’activa B4 (+8 h sobre l’holgura de T20).")

    add_h(doc, "T23. Proves d’integració i durciment", 3)
    add_p(doc, "22 h · perfil TEST · T21 < T23 · materials: pytest, recàrrega --force.")
    add_p(doc, "Bateria d’integració, límits de payload (B5: lots de 25 si Qdrant rebutja 32 MiB) i comprovació que MinIO no apareix al catàleg MCP. Holgura de 2 h: un retard curt es pot absorbir; un de llarg empeny T7c.")

    add_h(doc, "5.4 Taula resum, precedències i perfils", 2)
    add_table(
        doc,
        ["Codi", "Tasca", "h", "Perfil", "Precedència", "Materials"],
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
            ["T10", "Estat de l’art", "20", "SA", "—", "Articles RAG/RBAC"],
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
    add_caption(doc, "Taula 9. Resum de tasques (540 h). Elaboració pròpia.")
    add_p(doc, "Dependències: T1 < T2 < T3 < T4; T9 < T11 < T12 < T13 < T14 < T15 < T16 < T17 < T18 < T19; T19 < T20; T19 < T21; T18, T21 < T22; T21 < T23; T19, T21 < T6; T22, T23 < tancament de T7 < T8. T5 i T7 s’executen en paral·lel al desenvolupament.")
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
    add_caption(doc, "Taula 10. Hores per perfil executat per l’autor. Elaboració pròpia.")

    add_h(doc, "5.5 Estimacions, Gantt, sprints i PERT", 2)
    add_p(
        doc,
        "Les hores de construcció es justifiquen per analogia amb T13–T18 ja executades. "
        "T19 i T20 porten factor de risc ~1,5. T7 (90 h) absorbeix la memòria d’un TFG de "
        "18 ECTS. La Figura 1 i la Taula 9 comparteixen els mateixos codis i les mateixes hores.",
    )
    if gantt.exists():
        doc.add_picture(str(gantt), width=Inches(6.3))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_caption(doc, "Figura 1. Diagrama de Gantt (sprints a l’eix temporal; T5 i T7 intermitents). Elaboració pròpia.")
    add_p(doc, "Concurrència: T5 i T7 ocupen el període lectiu; T10 solapa T12–T14; T20 solapa T21–T23; T22 i T23 avancen en paral·lel després de T21.")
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
    add_caption(doc, "Taula 11. Correspondència sprint–tasca (S0 = 23/06–31/08; S10 = 19/01–28/01). Elaboració pròpia.")
    add_p(
        doc,
        "PERT del camí restant a partir del 21/10/2026 (Sabaté, 2026c). Camí crític: T19 "
        "(32 h) – T21 (24) – T22 (24) – T7c (28) – T8 (28) = 136 h ≈ 34 dies laborables. "
        "Holgura de T20: 22 h. Holgura de T23: 2 h. Qualsevol retard de T19 o T21 desplaça "
        "la lectura. La Figura 2 en recull el graf de precedències.",
    )
    pert = gantt.parent / "figura2_pert.png"
    if pert.exists():
        doc.add_picture(str(pert), width=Inches(6.3))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    else:
        add_p(
            doc,
            "T19 → T21 → T22 → T7c → T8 (crític). T19 → T20 → T7c (holgura 22 h). "
            "T21 → T23 → T7c (holgura 2 h).",
            italic=True,
        )
    add_caption(doc, "Figura 2. Graf PERT del tram restant. Elaboració pròpia.")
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
    add_caption(doc, "Taula 12. PERT compacte del tram restant. Elaboració pròpia.")

    add_h(doc, "5.6 Gestió del risc i plans B", 2)
    add_p(
        doc,
        "Els plans B no entren al Gantt. Llindar: si ΔH del camí crític supera 8 h en una "
        "sola T5, s’activa el pla el mateix dia. Si es repeteix a la T5 següent, es reestima "
        "el tram i, si cal, s’executa B2+B3.",
    )
    add_table(
        doc,
        ["Risc L1", "Pla B", "Activació / acció immediata", "Efecte durada", "Recursos extra"],
        [
            ["R-01 Drive", "B1. Corpus local", "T5 si Drive > 2 dies caigut / continuar amb manifest", "0 h (T13 feta)", "Cap"],
            ["R-05 MCP/OAuth", "B2. Bearer local", "Mateixa T5 si T19 ΔH > 8 h / tancar OAuth i documentar-ho", "−8 a −12 h T19", "Cap"],
            ["R-06 / correu", "B3. Treure T20", "Mateixa T5 si T20 bloqueja / treball futur", "0 h al crític", "Cap; −26 h DEV"],
            ["R-04 RAG", "B4. +8 h T18/T22", "T22 < 70 % cites / sprint extra amb holgura T20", "+8 h sobre holgura", "+API"],
            ["R-03 payload", "B5. Lots de 25", "Error Qdrant > 32 MiB / canviar batch", "+4 h T23", "Cap"],
            ["R-06 director", "B6. Asíncron", "2 T5 cancel·lades / correu + 1 tancament", "T5 comprimible", "Cap"],
            ["R-06 lectiu", "B7. Congelar T10", "Sobrecàrrega Q1 / prioritzar T19–T21", "0 h al crític", "Cap"],
        ],
    )
    add_caption(doc, "Taula 13. Plans B traçats als riscos del lliurament 1. Elaboració pròpia.")
    add_p(
        doc,
        "Es mantenen R-01 a R-06 del lliurament 1. Amb B2+B3 el producte mínim (Drive + RAG "
        "híbrid + ask MCP amb RBAC) conserva T7c i T8. El dipòsit el 16/01/2027 i la lectura "
        "el 28/01/2027 es consideren viables.",
    )


def _ch6(doc, add_p, add_h, add_table, add_caption):
    add_h(doc, "6. Gestió econòmica (pressupost)", 1)
    add_p(
        doc,
        "Aquest capítol correspon al lliurament 3, recalculat a 540 h i amb les correccions "
        "de fonts, criteri de reserva i control de gestió. Estructura del Mòdul 2.4 "
        "(Sabaté, 2026b): CPA per tasca, CG, amortització, contingència i imprevistos.",
    )
    add_h(doc, "6.1 Identificació dels costos", 2)
    add_p(doc, "S’identifiquen cinc blocs: personal per activitat (una partida per cada fila del Gantt), costos genèrics globals, amortització de maquinari, contingència del 15 % i reserva d’imprevistos només per als riscos que gasten diners extra si es materialitzen.")

    add_h(doc, "6.2 Cost de personal per activitat", 2)
    add_p(
        doc,
        "Les tarifes brutes parteixen del XVI Conveni col·lectiu estatal d’empreses de "
        "consultoria (Boletín Oficial del Estado, 2025), perfil júnior–mitjà, convertides "
        "amb 1.720 h/any. Cost empresa = brut × 1,3 (Sabaté, 2026b). La Taula 14 recull "
        "la font; la Taula 15, el CPA de les 23 tasques.",
    )
    add_table(
        doc,
        ["Perfil", "Sou brut anual", "Brut €/h", "Empresa €/h (×1,3)", "Font"],
        [
            ["PM", "36.120 €", "21,00", "27,30", "Conveni, grup titulat júnior"],
            ["SA", "31.820 €", "18,50", "24,05", "Conveni, analista júnior"],
            ["DEV", "27.520 €", "16,00", "20,80", "Conveni, programador júnior"],
            ["TEST", "24.940 €", "14,50", "18,85", "Conveni, QA júnior"],
            ["TW", "22.360 €", "13,00", "16,90", "Conveni, tècnic documentació"],
        ],
    )
    add_caption(doc, "Taula 14. Tarifes horàries. Elaboració pròpia a partir de BOE (2025) i Sabaté (2026b).")
    add_table(
        doc,
        ["Codi", "h", "Perfil", "Empresa €/h", "CPA €"],
        [
            ["T1", "16", "PM", "27,30", "436,80"],
            ["T2", "12", "PM", "27,30", "327,60"],
            ["T3", "14", "PM", "27,30", "382,20"],
            ["T4", "24", "PM", "27,30", "655,20"],
            ["T5", "20", "PM", "27,30", "546,00"],
            ["T6", "12", "PM", "27,30", "327,60"],
            ["T7", "90", "TW", "16,90", "1.521,00"],
            ["T8", "28", "TW", "16,90", "473,20"],
            ["T9", "22", "SA", "24,05", "529,10"],
            ["T10", "20", "SA", "24,05", "481,00"],
            ["T11", "20", "SA", "24,05", "481,00"],
            ["T12", "16", "DEV", "20,80", "332,80"],
            ["T13", "24", "DEV", "20,80", "499,20"],
            ["T14", "22", "DEV", "20,80", "457,60"],
            ["T15", "16", "DEV", "20,80", "332,80"],
            ["T16", "14", "DEV", "20,80", "291,20"],
            ["T17", "22", "DEV", "20,80", "457,60"],
            ["T18", "20", "DEV", "20,80", "416,00"],
            ["T19", "32", "DEV", "20,80", "665,60"],
            ["T20", "26", "DEV", "20,80", "540,80"],
            ["T21", "24", "DEV", "20,80", "499,20"],
            ["T22", "24", "TEST", "18,85", "452,40"],
            ["T23", "22", "TEST", "18,85", "414,70"],
            ["Total", "540", "", "", "11.520,60"],
        ],
    )
    add_caption(doc, "Taula 15. CPA per tasca del Gantt. Elaboració pròpia.")

    add_h(doc, "6.3 Costos genèrics", 2)
    add_p(doc, "Els CG no es desglossen per tasca. OpenAI és un càrrec real de 5,00 €. Cursor Prèmium és 20 €/mes × 8 mesos (juny–gener). L’electricitat usa 100 W × 540 h = 54 kWh × 0,18 €/kWh (Eurostat, 2025). Internet imputa el 25 % d’una quota de 50 €/mes.")
    add_table(
        doc,
        ["Partida", "Càlcul", "Import €"],
        [
            ["Saldo API OpenAI", "Càrrec registrat", "5,00"],
            ["Cursor Prèmium", "20 €/mes × 8 mesos", "160,00"],
            ["Electricitat", "0,10 kW × 540 h × 0,18 €/kWh", "9,72"],
            ["Internet", "50 € × 8 × 0,25", "100,00"],
            ["Total CG (sense amortització)", "", "274,72"],
        ],
    )
    add_caption(doc, "Taula 16. Costos genèrics. Elaboració pròpia.")

    add_h(doc, "6.4 Amortitzacions", 2)
    add_p(doc, "El maquinari ja és en propietat. S’amortitza la fracció d’ús: valor 1.800 €, vida útil 4 anys × 8 h/dia × 365 = 11.680 h (Sabaté, 2026b). El programari de la pila és lliure i s’amortitza a 0 €.")
    add_table(
        doc,
        ["Recurs", "Valor €", "Vida útil (h)", "Ús (h)", "Amortització €"],
        [
            ["Portàtil", "1.500", "11.680", "540", "69,35"],
            ["Monitor i perifèrics", "300", "11.680", "540", "13,87"],
            ["Docker, PG, Qdrant, MinIO, Python, Zotero", "0", "—", "540", "0,00"],
            ["Total", "1.800", "", "540", "83,22"],
        ],
    )
    add_caption(doc, "Taula 17. Amortitzacions. Elaboració pròpia.")

    add_h(doc, "6.5 Contingència, imprevistos i total", 2)
    add_p(doc, "Subtotal = CPA + CG + amortització = 11.520,60 + 274,72 + 83,22 = 11.878,54 €. Contingència del 15 % = 1.781,78 €, rati habitual del sector quan el detall és per tasca.")
    add_p(doc, "Criteri de la reserva: només hi entren riscos que, si es materialitzen, gasten hores DEV o API de més. R-01, B3, B6 i B7 redueixen abast o consumeixen holgura: valor esperat 0 €.")
    add_table(
        doc,
        ["Risc", "Cost si succeeix", "p", "Valor esperat €"],
        [
            ["R-05 / B2 (10 h DEV)", "208,00", "0,25", "52,00"],
            ["R-04 (8 h DEV + 5 € API)", "171,40", "0,30", "51,42"],
            ["R-03 / B5 (4 h DEV)", "83,20", "0,20", "16,64"],
            ["R-01, B3, B6, B7", "0,00", "—", "0,00"],
            ["Total reserva", "", "", "120,06"],
        ],
    )
    add_caption(doc, "Taula 18. Reserva d’imprevistos. Elaboració pròpia.")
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
    )
    add_caption(doc, "Taula 19. Pressupost consolidat. Elaboració pròpia.")

    add_h(doc, "6.6 Control de gestió", 2)
    add_p(doc, "Periodicitat. Presa de dades cada divendres i revisió a cada T5 (setze punts). Responsable de recollir: l’autor en perfil PM. Responsable de validar: l’autor a la T5, amb el director com a contrast d’abast. Font: full de temps i extractes (API, Cursor, llum).")
    add_p(doc, "Indicadors. Dh,i = (Hreal,i − Hplan,i) × CostEmpresa_i. DCPA = Σ CPAreal − Σ CPAplan. DCG = CGreal − CGplan. Dcont = ús de la contingència / 1.781,78 €. Dres = ús de la reserva / 120,06 €. DT = executat − 13.780,38 €.")
    add_table(
        doc,
        ["Partida", "Llindar", "Acció correctora"],
        [
            ["Hores d’una tasca", "|Dh,i| > 10 % de Hplan,i", "Reestimar a la T5; si és crítica, pla B"],
            ["Camí crític", "ΔH > 8 h en una T5", "Activar B2/B4 el mateix dia"],
            ["CPA acumulat", "|DCPA| > 8 %", "Reassignar hores; no contractar"],
            ["CG (API/Cursor)", "DCG > 20 €", "Aturar crides no essencials"],
            ["Contingència", "Dcont > 50 % abans de T22", "Congelar abast no crític (B3, B7)"],
            ["Reserva", "Qualsevol ús", "Anotar el risc; no reomplir"],
        ],
    )
    add_caption(doc, "Taula 20. Llindars i accions per partida. Elaboració pròpia.")
    add_p(doc, "Les hores es controlen amb el Gantt. Els CG, amb factures. La contingència no finança un canvi d’abast. La reserva només es toca si s’activa B2, B4 o B5.")


def _ch7(doc, add_p, add_h, add_table, add_caption):
    add_h(doc, "7. Informe de sostenibilitat", 1)
    add_p(doc, "Correspondència amb la fita inicial de l’informe (files I; Sabaté, 2026d). S’ha respost l’enquesta EDINSOST (https://bit.ly/3wZjPLw). El professorat de GEP no avalua el contingut d’aquest capítol, només si s’ha fet; el director i el tribunal el tornaran a mirar a les fites del TFG.")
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
        "El cost estimat de realitzar el projecte és 13.780,38 € (Taula 19), dominat pel "
        "CPA d’un sol estudiant valorat a preu de consultoria júnior (11.520,60 €). El "
        "desembors real de caixa és d’un altre ordre: uns 165 € de Cursor i OpenAI, més "
        "electricitat i una fracció d’internet. El pressupost GEP mostra el cost "
        "d’oportunitat si aquella feina es contractés, no el que pagarà Telecogresca. "
        "No hi ha llicències de programari propietari ni compra de maquinari. El factor "
        "que més encareix el projecte és el temps de l’autor; el que més l’abarateix, "
        "haver reutilitzat el portàtil i peces obertes.",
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
        "amb relleu anual i documents sensibles— i a la normativa FIB de 540 h. El que "
        "he après de l’enquesta EDINSOST és que «el sistema és útil» no equival a "
        "sostenibilitat social: cal preguntar qui queda exclòs (membres sense amfitrió "
        "MCP, seccions sense etiqueta, juntes que no documentin els grants).",
    )
    add_h(doc, "7.4.2 Vida útil", 3)
    add_p(
        doc,
        "Avui el problema social és la pèrdua de memòria institucional i el risc de "
        "filtrar actes de junta a qualsevol membre. La millora de qualitat de vida és "
        "temps de junta (consultar en lloc de rebuscar) i confidencialitat entre "
        "seccions. La necessitat és real mentre el relleu de càrrecs sigui anual i el "
        "corpus creixi; no ho seria en un grup de cinc persones amb una sola carpeta "
        "pública. Telecogresca no és aquest cas. El sistema no substitueix l’acord "
        "polític sobre qui pot llegir què: només l’aplica. El perill social a cinc anys "
        "és un RBAC abandonat (grants obsolets): el manual ha d’incloure el procediment "
        "de donar i treure un rol.",
    )


def _ch8(doc, add_p, add_h):
    add_h(doc, "8. Referències", 1)
    add_p(doc, "Les cites in-text segueixen (Cognom, any). La llista s’ordena alfabèticament i comparteix un sol estil.", italic=True, size=10)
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
