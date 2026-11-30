# TelecogRescaLab Secure RAG

**Lliurament 2 — Planificació temporal**

| | |
| :--- | :--- |
| **Autor** | Martí Constans |
| **Director/a del TFG** | *[nom del director/a]* |
| **Ponent** | *[si escau]* |
| **Tutor/a de Gestió de Projectes** | *[nom del tutor/a]* |
| **Centre** | Facultat d’Informàtica de Barcelona (FIB), UPC |
| **Estudis** | Grau en Enginyeria Informàtica |
| **Data** | 28 de setembre de 2026 |

---

**Índex.** 1. Dades globals i mètode. 2. Descripció de les tasques. 3. Taula resum, seqüència i recursos. 4. Estimacions, Gantt i camí crític. 5. Gestió del risc i plans B. 6. Referències.

---

## 1. Dades globals i mètode

Aquest document programa l’execució **total** del TFG, des de l’arrencada fins a la lectura, amb les eines del mòdul de gestió del temps: definició d’activitats, precedències final–inici, estimació en hores i programació amb diagrama de Gantt i anàlisi PERT (Project Management Institute, 2021; Rodríguez, García i Lamarca, 2007). Les tasques de gestió (contextualització, planificació, pressupost, sostenibilitat, reunions i memòria) s’inclouen explícitament; no es planifica només el desenvolupament (Sabaté, 2026a).

**Taula 1.** Paràmetres del calendari. Elaboració pròpia.

| Paràmetre | Valor |
| :--- | :--- |
| Data d’inici | 23 de juny de 2026 |
| Inici del ritme continuat | 1 de setembre de 2026 |
| Data de tancament de la memòria / dipòsit | 16 de gener de 2027 |
| Data prevista de lectura | 28 de gener de 2027 |
| Durada de calendari | 220 dies (23/06/2026 – 28/01/2027) |
| Dedicació total | **445 hores** (equivalent a 18 ECTS) |
| Ritme d’estiu (23/06 – 31/08) | 2 h/dia, 3 dies/setmana (≈ 6 h/setmana) |
| Ritme lectiu (01/09 – 16/01) | **4 hores/dia laborable** (dilluns–divendres) |
| Nadal (22/12/2026 – 06/01/2027) | 8 h de memòria, sense desenvolupament |
| Recurs humà | un sol estudiant (cap de projecte, analista i desenvolupador) |

El ritme de 4 h/dia laborable és el que permet llegir el Gantt: una tasca de 16 h ocupa quatre dies laborables, no quatre setmanes. L’estiu es reserva a exploració i arquitectura (baixa intensitat), coherent amb un arrencada a finals de juny i un treball continuat a partir de setembre. Els festius (11 de setembre, 12 d’octubre, pont de Nadal i Reis) no compten com a dies laborables.

**Mètode.** Es combina una programació predictiva (Gantt + PERT amb precedències final–inici) amb iteracions de dues setmanes a la part d’enginyeria, a l’estil Scrum d’un sol desenvolupador (Schwaber i Sutherland, 2020). És l’opció 1 de Sabaté (2026a, p. 15-17): les tasques són files i els *sprints* ocupen l’eix temporal. El Gantt no és seqüencial: la memòria (T7) i el seguiment (T5) s’activen de manera intermitent en paral·lel al desenvolupament.

**Sprints previstos** (dues setmanes, tret de l’exploració d’estiu): S0 23/06–31/08; S1 01/09–14/09; S2 15/09–28/09; S3 29/09–12/10; S4 13/10–26/10; S5 27/10–09/11; S6 10/11–23/11; S7 24/11–07/12; S8 08/12–21/12; S9 07/01–16/01; S10 19/01–28/01.

---

## 2. Descripció de les tasques

Les activitats es descriuen a **nivell de tasca**, no de fase. L’estimació figura entre parèntesis. El recurs humà és sempre l’autor, llevat de T5, T6 i T8 (director/a). Els recursos materials comuns són un ordinador portàtil, Docker Desktop, Git/GitHub, l’API d’OpenAI i el corpus de Drive de Telecogresca; els específics es indiquen a la tasca.

**Gestió del projecte**

- **T1 Context i abast (12 h).** Redacció de la contextualització, objectius, alternatives i obstacles. Recurs: bibliografia FIB i repositori. Precedència: cap (arrenca amb S0/S1).
- **T2 Planificació temporal (8 h).** EDT, estimacions, Gantt i PERT d’aquest lliurament. Recurs: apunts de gestió del temps. T1 < T2.
- **T3 Pressupost i sostenibilitat (9 h).** Costos per tasca, amortitzacions, contingència i matriu de sostenibilitat. T2 < T3.
- **T4 Integració de la fita inicial (18 h).** Síntesi de T1–T3 amb el retorn rebut, document únic. T3 < T4.
- **T5 Reunions de seguiment (16 h).** Dotze sessions de ~1,25 h amb el director/a, cada dues setmanes de setembre a gener. S’activa i es desactiva. Recurs: director/a (16 h) i autor. Concurrent amb T7 i el desenvolupament.
- **T6 Fita de seguiment del TFG (8 h).** Informe d’estat, demo i replanificació si cal. T19, T21 < T6.
- **T7 Redacció de la memòria (64 h).** Tasca homogènia de documentació tècnica i acadèmica, concurrent des de S1 fins al dipòsit. El mòdul admet més de 50 h si la feina és la mateixa (Sabaté, 2026a). Recurs: Zotero, plantilla FIB. Es tanca després de T22 i T23.
- **T8 Preparació i defensa (18 h).** Diapositives, assaig i lectura. T7 < T8.

**Anàlisi i disseny**

- **T9 Requisits i arquitectura de referència (20 h).** Actors, INV-1/INV-3, pila PostgreSQL + Qdrant + MinIO + MCP. S0. Recurs: documentació MCP i Qdrant.
- **T10 Estat de l’art RAG, RBAC i MCP (16 h).** Lectura i fitxes (Lewis et al., 2020; Anthropic, 2025). Concurrent amb T9 i T7.
- **T11 Disseny de l’esquema i de les invariants (18 h).** SQL, payload opac de Qdrant, claus de MinIO. T9 < T11.

**Construcció**

- **T12 Infraestructura local (16 h).** Compose, volums, migracions, `.env`. T11 < T12.
- **T13 Ingestió de Google Drive (24 h).** OAuth, descobriment, exportació, manifest. T12 < T13. Recurs: compte `marticonstans@gmail.com`, API Drive.
- **T14 Extracció PDF/DOC/DOCX/ODT (22 h).** Blocs amb localitzador. T13 < T14.
- **T15 Extracció de fulls de càlcul i redacció de DNI (16 h).** Capçaleres adaptatives, resum per pestanya, `[DNI_REDACTAT]`. T14 < T15.
- **T16 Fragmentació i prefix de metadades (14 h).** 256/24 tokens, una fila per chunk. T15 < T16.
- **T17 Càrrega idempotent MinIO / PostgreSQL / Qdrant (22 h).** Ordre de writes, lots de 100 punts. T16 < T17.
- **T18 Cerca híbrida i rerànquing local (18 h).** Dense + BM25, top-50 → top-10, FlashRank. T17 < T18.
- **T19 Frontera MCP i RBAC (28 h).** Eines, OAuth, prefiltre per `tag`, auditoria. Sobreestimada (risc alt). T18 < T19. Recurs: SDK MCP v2.
- **T20 Connector de correu (24 h).** Gmail API / IMAP, neteja de fils. T19 < T20 (pot anar en paral·lel dèbil amb T21). Recurs: bústia de l’associació.
- **T21 Eina MCP de recuperació (20 h).** Consulta autoritzada, cites, fail-closed. T19 < T21.
- **T22 Avaluació qualitativa del RAG (18 h).** Joc de preguntes (entitats, llistes, actes). T21, T18 < T22.
- **T23 Proves d’integració i durciment (16 h).** Pytest, recàrrega `--force`, límits de payload. T21 < T23.

A 28/09/2026, T1, T2, T9, T11–T18 estan executades o en tancament; el camí crític restant és T19 → T21 → T22 → tancament de T7 → T8.

---

## 3. Taula resum, seqüència i recursos

**Taula 2.** Resum de tasques: codi, hores, precedència (final–inici) i recursos específics. Recurs humà: autor, tret de T5, T6 i T8. Elaboració pròpia.

| Codi | Tasca | h | Precedència | Recursos específics |
| :--- | :--- | ---: | :--- | :--- |
| T1 | Context i abast | 12 | — | bibliografia, repositori |
| T2 | Planificació temporal | 8 | T1 | apunts de programació |
| T3 | Pressupost i sostenibilitat | 9 | T2 | full de càlcul, enquesta |
| T4 | Integració fita inicial | 18 | T3 | retorn del tutor/a |
| T5 | Reunions de seguiment | 16 | — (cicle) | director/a, calendari |
| T6 | Fita de seguiment TFG | 8 | T19, T21 | Racó, demo |
| T7 | Memòria | 64 | T1 (inici); T22, T23 (tancament) | Zotero, plantilla FIB |
| T8 | Defensa | 18 | T7 | aula, diapositives |
| T9 | Requisits i arquitectura | 20 | — | docs MCP/Qdrant |
| T10 | Estat de l’art | 16 | — | articles RAG/RBAC |
| T11 | Esquema i invariants | 18 | T9 | PostgreSQL, Qdrant |
| T12 | Infraestructura Docker | 16 | T11 | Docker, Compose |
| T13 | Ingestió Drive | 24 | T12 | API Drive, OAuth |
| T14 | Extracció documents | 22 | T13 | pdfplumber, olefile |
| T15 | Excel i DNI | 16 | T14 | openpyxl, xlrd |
| T16 | Fragmentació | 14 | T15 | tiktoken |
| T17 | Loader idempotent | 22 | T16 | MinIO, psycopg, Qdrant |
| T18 | Híbrid i rerank | 18 | T17 | FlashRank, OpenAI |
| T19 | MCP i RBAC | 28 | T18 | SDK MCP, OAuth |
| T20 | Connector correu | 24 | T19 | Gmail/IMAP |
| T21 | Eina de recuperació | 20 | T19 | MCP, PostgreSQL |
| T22 | Avaluació RAG | 18 | T18, T21 | joc de consultes |
| T23 | Integració i durciment | 16 | T21 | pytest |
| | **Total** | **445** | | |

Dependències formals (T_i < T_j significa que T_i acaba abans que T_j comenci): T1 < T2 < T3 < T4; T9 < T11 < T12 < T13 < T14 < T15 < T16 < T17 < T18 < T19; T19 < T20; T19 < T21; T18, T21 < T22; T21 < T23; T19, T21 < T6; T22, T23 < tancament T7 < T8. T5 i T7 (cos de la memòria) no bloquegen el desenvolupament: relació d’execució paral·lela amb T12–T23.

---

## 4. Estimacions, Gantt i camí crític

Les hores es justifiquen per analogia amb feina ja feta (T13–T18) i per ràtios de risc de programari (Sabaté, 2026a): T12–T18 es consideren risc baix (+10 % ja incorporat); T19 i T20, risc alt (factor ~1,5 sobre una base de 18 h i 16 h). T7 (64 h) és el volum habitual de memòria d’un TFG de 18 ECTS, repartit al llarg de 20 setmanes (~3 h/setmana més un tancament de 24 h a l’S9).

**Figura 1.** Diagrama de Gantt (opció 1: *sprints* a l’eix temporal). Les barres de T5 i T7 són intermitents. Elaboració pròpia.

![Figura 1. Diagrama de Gantt del TFG. Quatre hores per dia laborable des de l'1 de setembre de 2026. Elaboració pròpia.](figura1_gantt.png)

La **Figura 1** mostra concurrència real: T5 i T7 ocupen tot el període lectiu; T10 solapa T12–T14; T20 (correu) solapa T21–T22; T23 solapa T22. El desenvolupament no espera la memòria, ni les reunions bloquegen el codi.

**Taula 3.** Vista compacta per *sprint* (x = treball previst). Elaboració pròpia.

| Tasca | S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| T1–T4 gestió documental | | x | x | x | | | | | | | |
| T5 seguiment | | x | x | x | x | x | x | x | x | x | |
| T7 memòria | | x | x | x | x | x | x | x | x | x | |
| T9–T11 anàlisi | x | x | | | | | | | | | |
| T12–T18 pila RAG | | x | x | x | | | | | | | |
| T19 MCP/RBAC | | | | | x | x | | | | | |
| T20 correu | | | | | | | x | | | | |
| T21–T23 recuperació i proves | | | | | | x | x | x | | | |
| T6 fita seguiment | | | | | | | | x | | | |
| T8 defensa | | | | | | | | | | | x |

**Figura 2.** Graf PERT simplificat del camí restant a partir del 13/10/2026 (durades en hores). Nodes amb MIC/MAC. Elaboració pròpia, regles de Sabaté (2026b).

```mermaid
flowchart LR
  N0["0\nMIC=0 MAC=0"] -->|T19 28h| N1["1\nMIC=28 MAC=28"]
  N1 -->|T21 20h| N2["2\nMIC=48 MAC=48"]
  N1 -->|T20 24h| N3["3\nMIC=52 MAC=66"]
  N2 -->|T22 18h| N4["4\nMIC=66 MAC=66"]
  N2 -->|T23 16h| N4
  N3 -->|virtual 0h| N4
  N4 -->|T7c 24h| N5["5\nMIC=90 MAC=90"]
  N5 -->|T8 18h| N6["6\nMIC=108 MAC=108"]
```

Camí crític: **T19 – T21 – T22 – T7c – T8** (108 h ≈ 27 dies laborables ≈ 5,5 setmanes d’enginyeria més tancament). Qualsevol retard a T19 o T21 desplaça la lectura. Holgura de T20: H = MAC(N4) − MIC(N1) − 24 = 66 − 28 − 24 = **14 h** (~3,5 dies). Holgura de T23: H = 66 − 48 − 16 = **2 h**. Control: cada T5 es compara hores reals vs. programades; si el camí crític deriva més de 8 h, s’activa el pla B corresponent (apartat 5) abans d’allargar el calendari.

---

## 5. Gestió del risc i plans B

Els obstacles enllacen amb els identificats a l’abast (lliurament 1): dependència d’APIs externes, qualitat del corpus, complexitat de l’autorització i calendari d’una sola persona. Les tasques B **no entren al Gantt**; es guarden per si el risc es materialitza. L’últim dia útil (16/01) continua essent viable perquè cada pla B o bé consumeix holgura, o bé redueix abast no crític (Sabaté, 2026a).

**Taula 4.** Riscos, pla B (tasques alternatives), efecte sobre la durada i recursos extra. Elaboració pròpia.

| Risc (lligat a l’abast) | Pla B (fora del Gantt) | Efecte en la durada | Recursos extra |
| :--- | :--- | :--- | :--- |
| R1. OAuth/Drive inestable | B1. Corpus local ja baixat; aturar T13 | 0 h al camí crític (T13 feta) | cap |
| R2. MCP/OAuth (T19) s’allarga | B2. Demo amb `test_search.py` + filtre SQL de tags; ajornar OAuth | −8 a −12 h a T19; T21 s’acurta | cap; redueix abast de l’auth externa |
| R3. Correu (T20) bloqueja | B3. **Treure T20 de l’abast** i documentar-ho com a treball futur | 0 h al crític (T20 té 14 h d’holgura); s’alliberen 24 h | cap |
| R4. Qualitat RAG insuficient | B4. Més hores a T18/T22 (rechunk, top-k); joc de consultes tancat | +8 h sobre holgura de T20/T10 | +cost d’API d’embeddings |
| R5. Límit de payload Qdrant | B5. Ja mitigat (lots de 100); si falla, lots de 25 | +4 h a T23 | cap |
| R6. Indisponibilitat del director/a | B6. Asíncron (correu) i una sola sessió de tancament | 0 h si T5 es comprimeix a 8 h | cap |
| R7. Sobrecàrrega lectiva Q1 | B7. Congelar T10 i estètica; prioritzar T19–T21 | 0 h al crític | cap |

La **sobreestimació** de T19 (28 h) i T20 (24 h) és el primer matalàs. Si R2 i R3 es disparen alhora, s’executen B2 i B3: el producte mínim és ingestió Drive + RAG híbrid + eina de consulta amb RBAC sobre PostgreSQL, sense correu i amb autenticació simplificada. Això redueix ~32 h de treball no crític i deixa intactes T7c i T8. El projecte **acaba a temps** el 16/01/2027 (memòria) i el 28/01/2027 (lectura).

**Indicadors de control** (a cada T5): (i) desviació d’hores del camí crític ΔH = H_real − H_plan; (ii) percentatge de T19/T21 completat; (iii) nombre de consultes del joc de T22 que citen la font correcta. Llindar d’activació del pla B: ΔH > 8 h en dues T5 consecutives.

---

## 6. Referències

Anthropic (2025). *Model Context Protocol specification*. https://modelcontextprotocol.io

Lewis, P. et al. (2020). Retrieval-augmented generation for knowledge-intensive NLP tasks. *Advances in Neural Information Processing Systems*, 33, 9459–9474.

Project Management Institute (2021). *A Guide to the Project Management Body of Knowledge (PMBOK Guide)* (7a ed.). Newtown Square: PMI.

Rodríguez, J. R.; García, J.; Lamarca, I. (2007). *Gestión de proyectos informáticos: métodos, herramientas y casos*. Barcelona: Editorial UOC.

Sabaté, F. (2026a). *Mòdul 2.3. Gestió del temps*. GEP, Departament d’Organització d’Empreses, FIB-UPC.

Sabaté, F. (2026b). *Mòdul 2.3.1. Construcció millorada de PERTs*. GEP, Departament d’Organització d’Empreses, FIB-UPC.

Schwaber, K.; Sutherland, J. (2020). *The Scrum Guide*. https://scrumguides.org
