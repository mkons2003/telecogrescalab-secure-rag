# Entrega 1 — Contextualització i abast

**Assignatura:** Gestió de Projectes (GEP)  
**Titulació:** Grau en Enginyeria Informàtica — especialitat Enginyeria del Software  
**Centre:** Facultat d’Informàtica de Barcelona (FIB), Universitat Politècnica de Catalunya (UPC)  
**Treball:** Treball de Fi de Grau (TFG)

| Camp | Valor |
| :--- | :--- |
| **Títol del TFG** | Disseny i implementació d’una arquitectura RAG híbrida amb control d’accés basat en rols (RBAC) mitjançant el Model Context Protocol (MCP) per a documents de l’associació estudiantil Telecogresca |
| **Títol curt** | TelecogRescaLab Secure RAG |
| **Estudiant** | Martí Constans |
| **Director/a** | *[Completar amb el nom del director o directora i el departament]* |
| **Entitat beneficiària** | Associació estudiantil Telecogresca (UPC) |
| **Curs** | 2025–2026 |

**Resum de la idea.** El TFG desenvolupa un assistent de recuperació augmentada (RAG) *security-by-design* sobre el corpus intern de Telecogresca (actes, cartells, documents de Drive i, en una fase posterior, llistes de correu). La recuperació no es fa contra un índex obert: cada crida d’un model passa per un servidor MCP que aplica dos controls independents (àmbits OAuth 2.1 sobre les eines, i permisos PostgreSQL sobre els documents), i la cerca vectorial a Qdrant es prefiltra sempre per les etiquetes que el rol del subjecte té concedides. El sistema cobreix una necessitat concreta de l’associació: consultar històric sense exposar material intern o restringit a qualsevol persona (o a qualsevol agent) que pugui formular una pregunta.

---

## 1. Context i justificació de la temàtica

### 1.1 Introducció i context

Aquest Treball de Fi de Grau s’inscriu en l’especialitat d’Enginyeria del Software de la FIB i combina, de manera deliberada, tres àmbits que sovint es tracten per separat a la literatura i als productes comercials: (i) sistemes de recuperació d’informació sobre corpus heterogenis; (ii) governança de dades i control d’accés; i (iii) la interfície entre models de llenguatge i eines externes.

Telecogresca és una associació estudiantil amb un volum creixent de documentació operativa —actes de reunions, pressupostos, cartells, correus i fitxers ofimàtics en formats diversos (PDF, DOCX, DOC, ODT, fulls de càlcul)— dipositada principalment a Google Drive i a bústies de correu. Aquest material és la memòria institucional de l’associació, però avui només és recuperable per cerca lexical al Drive, per memòria de les persones que el van produir, o per relectura manual. Un assistent RAG permetria formular preguntes en llenguatge natural («quin pressupost es va aprovar per a cartells el 2024?») i obtenir respostes amb citació a la pàgina o secció d’origen.

El risc no és tècnicament menor. Un índex vectorial sense autorització per document converteix tot el corpus en un únic espai de cerca. Qualsevol persona —o qualsevol agent de model— que pugui arribar al punt d’entrada recuperaria indistintament material publicable, actes internes i documents restringits. En un context associatiu universitari això xoca amb el principi de minimització (Reglament (UE) 2016/679, art. 5.1.c) i amb la necessitat d’una pista d’auditoria (art. 30) sobre qui ha consultat què.

El marcatge acadèmic del treball no és «construir un xat amb embeddings», sinó **demostrar que es pot dissenyar un RAG en què el protocol d’invocació del model sigui la frontera d’autorització**, no un transport afegit a posteriori. El Model Context Protocol (MCP) defineix un model client–servidor en què l’amfitrió del model (Claude o qualsevol agent compatible) és el *client* i el sistema d’aquest TFG és el *servidor de recursos*. Publicar les capacitats RAG com a *tools* MCP permet que cada crida sigui un acte autoritzable: autenticació OAuth 2.1, comprovació d’àmbits, resolució de tags a PostgreSQL, prefiltre a Qdrant i registre a `audit_logs`, en aquest ordre i amb fallada tancada.

#### Conceptes clau

Per llegir la resta del document cal fixar uns quants termes, perquè el disseny descansa sobre distincions que els productes RAG comercials solen difuminar.

| Terme | Definició operacional en aquest TFG |
| :--- | :--- |
| **RAG** (*Retrieval-Augmented Generation*) | Arquitectura en què un model de llenguatge no respon només amb paràmetres entrenats, sinó amb fragments recuperats d’un corpus. La qualitat de la resposta depèn de la qualitat i de la *selecció autoritzada* d’aquests fragments [1]. |
| **RBAC** | Control d’accés basat en rols. Un usuari té un rol; el rol té concessió sobre un conjunt d’etiquetes (`document_tags`); cada document porta exactament una etiqueta. La concessió es llegeix de PostgreSQL a cada crida, no del token [2]. |
| **Prefiltre (INV-1)** | La cerca ANN a Qdrant **sempre** porta un filtre de payload derivat de les etiquetes concedides. Un conjunt d’etiquetes buit **denega** la crida; no es tradueix mai en una cerca sense filtre, perquè Qdrant no té usuaris i una cerca no filtrada travessa tota la col·lecció. |
| **MCP** | Protocol obert per exposar eines i recursos a un amfitrió de model. En aquest TFG el servidor MCP és l’**única** via d’un model cap a les dades; el text dels fragments no es publica com a *resource* (s’hi adjuntaria al *prompt* sense passar per l’eina) [3]. |
| **Servidor de recursos OAuth 2.1** | El servidor MCP valida tokens, no els emet. Els tokens van lligats a l’audiència `MCP_RESOURCE_SERVER_URL` (RFC 8707) i el servidor publica metadades RFC 9728 [4], [5]. |
| **Pila híbrida** | PostgreSQL 16 (identitat, RBAC, registre documental, auditoria), Qdrant (vectors amb prefiltre de payload) i MinIO (blobs crus, mai exposats per MCP). Cap dels tres magatzems no serveix òptimament els cinc *workloads* del sistema; d’aquí la separació. |
| **Traçabilitat per bloc** | El text no s’extreu com una cadena plana. Cada bloc d’extracció porta un *locator* (pàgina PDF, paràgraf DOCX, peça de taula Word 97, element ODT). El *chunking* conserva blocs sencers perquè la citació pugui nomenar la secció, no un desplaçament de caràcters. |

El desenvolupament es fa en un repositori privat (`telecogrescalab-secure-rag`), amb Python 3.11+, `docker-compose` per als tres magatzems i un treballador d’ingesta que ja recorre Drive, extreu, trosseja, incrusta i persisteix de manera idempotent. Aquest estat no redueix l’abast de l’Entrega 1: el que es contextualitza aquí és el *projecte de TFG*, no només el que ja està escrit.

### 1.2 Identificació del problema

El problema que es vol resoldre no és l’absència d’un LLM, sinó l’absència d’un **canal d’interrogació del corpus associatiu que sigui alhora útil i defensable**. Es descompon en quatre deficiències observables.

**D1 — Recuperació ineficaç del coneixement intern.** Les actes i els documents de planificació viuen a Drive, amb noms de fitxer inconsistents, formats heretats (`.doc`, `.odt`) i carpetes que barregen material publicable i intern. La cerca nativa de Drive és lexical i no retorna citacions estructurades. El coneixement operacional de l’associació depèn de persones concretes; quan marxen, el cost de redescobrir una decisió antiga és alt.

**D2 — Heterogeneïtat de formats i pèrdua de context.** Un corpus real no és un conjunt de PDF amb capa de text neta. Inclou exportacions de Google Docs, Word 97-2003 (taula de peces OLE2, instruccions de camps), ODT amb revisions rastrejades i anotacions, fulls de càlcul i HTML. Una extracció naïf (bytes imprimibles, o tot el `content.xml`) indexa text que el document *no diu*: fórmules `HYPERLINK`, paràgrafs esborrats, metadades de comentari. Si aquest text s’incrusta, l’assistent pot citar-lo com a fet.

**D3 — Control d’accés inexistent o post-hoc en RAG.** La majoria d’assistents RAG aplicen el control d’accés *després* de recuperar els *k* fragments més similars, o el deleguen a un *prompt* («no revelis documents confidencials»). El postfiltre és incomplet (el model ha vist el fragment denegat) i el *prompt* no és un mecanisme d’autorització. En un índex compartit, l’absència de prefiltre és una filtració estructural, no un error de configuració [6].

**D4 — Absència d’auditoria atribuïble.** Sense un registre d’invocacions (eina, subjecte, àmbits, etiquetes concedides, denegació o èxit), no es pot demostrar ni que l’RBAC ha aguantat ni qui ha accedit a quin material. Per a una associació que tracta dades de membres, això incompleix l’esperit de l’art. 30 del RGPD fins i tot si el tractament és de baix risc.

El problema, enunciat com a necessitat d’enginyeria, és:

> Cal un sistema que (a) ingereixi el corpus real de Telecogresca amb traçabilitat fins a la pàgina o secció, (b) permeti interrogació en llenguatge natural via un amfitrió de model, i (c) garanteixi que cap crida no recuperi un document per al qual el rol del subjecte no té concessió, amb evidència d’auditoria tant dels èxits com de les denegacions.

No és un problema de «més precisió semàntica». És un problema de **frontera de confiança**: el model i el seu amfitrió són *no confiables* respecte al corpus; el servidor MCP, PostgreSQL i el prefiltre de Qdrant són la base de confiança.

### 1.3 Actors implicats (*stakeholders*)

| Actor | Rol en el projecte | Interessos i constriccions |
| :--- | :--- | :--- |
| **Estudiant (Martí Constans)** | Autor del TFG, dissenyador i implementador únic de la pila, de l’ingesta i del servidor MCP. | Lliurar un sistema demostrable dins el calendari GEP+TFG; mantenir el rigor de les invariants de seguretat (INV-1 prefiltre, INV-3 auditoria) encara que redueixi l’amplitud funcional. |
| **Director/a del TFG** | Ponència acadèmica, validació d’abast i de rigor metodològic. | Que el treball sigui avaluable com a enginyeria del software (arquitectura, requisits, proves, risks), no com a demostració d’un *wrapper* sobre una API comercial. |
| **Junta i membres de Telecogresca** | Entitat beneficiària i usuaris finals del coneixement recuperat (consulta d’actes, precedents, material intern). | Utilitat real sobre el *seu* Drive; que un membre amb rol restringit no llegeixi actes o dades que no li corresponen; que el material publicable (cartells) pugui ser consultable amb un rol més ampli. |
| **Administrador de l’associació (rol `admin` del sistema)** | Concedeix tags a rols a `role_permissions`; no el loader. | Control explícit de qui llegeix què. Sembrar el *nom* d’una etiqueta no ha de concedir accés. |
| **Amfitrió del model (Claude o agent MCP)** | Client MCP; no és usuari humà. | Invocar `rag:search` / `rag:read_document` amb un token d’audiència correcta. No ha de poder llegir MinIO ni adjuntar text de fragments com a *resource*. |
| **Proveïdors de servei (Google, OpenAI)** | Drive com a font d’ingesta; embeddings `text-embedding-3-small`. | Dependència externa: quota, cost, residència de dades. El disseny preveu un embedder determinista només per exercir el *pipeline* fora de línia, mai com a substitut semàntic silenciat. |
| **FIB / UPC** | Marc institucional del TFG i de GEP. | Compliment formal de lliuraments, propietat intel·lectual acadèmica, i tractament de dades d’acord amb la normativa universitària i el RGPD. |

La relació crítica és la de **separació de poders**: l’estudiant implementa el loader i el servidor; l’administrador de l’associació decideix les concessions; el token OAuth no amplia visibilitat documental. Aquesta separació és un requisit de disseny, no un detall d’implementació.

### 1.4 Solucions existents i justificació

L’estat de l’art es pot agrupar en quatre famílies. Cap no satisfà simultàniament corpus heterogeni d’associació, RBAC per document, prefiltre vectorial i frontera MCP.

| Família | Exemples | Punts forts | Punts febles respecte a aquest TFG |
| :--- | :--- | :--- | :--- |
| **Cerca nativa del Drive** | Google Drive search | Ja desplegada; respecta ACL de Google. | No ragiona ni cita seccions; no unifica correu; no exposa una API d’agent; les ACL de Drive no es tradueixen a rols de l’associació (junta, membre, públic). |
| **Assistents RAG comercials** | ChatGPT amb *file search*, Custom GPTs, Claude Projects | Baixa fricció; bona qualitat generativa. | El corpus puja a un tenant de tercers; el control d’accés és el del producte, no el de Telecogresca; no hi ha prefiltre demostrable ni auditoria pròpia; formats heretats i PII queden fora del control de l’associació. |
| **Frameworks RAG de desenvolupador** | LangChain, LlamaIndex, Haystack | Connectors, *splitters*, avaluació. | Són biblioteques, no un sistema d’autorització. El patró habitual (recuperar *k* i després filtrar) viola INV-1. MCP, si s’usa, sol ser transport cap al model, no frontera d’entrada. |
| **Plataformes «enterprise RAG»** | Azure AI Search + on-your-data, Glean, private ChatGPT Enterprise | RBAC d’empresa, SSO, auditoria. | Cost i acoblament a un núvol concret; sobredimensionades per a una associació estudiantil; el model d’autorització no és el de tags de Telecogresca ni és inspeccionable com a artefacte de TFG. |

#### Anàlisi DAFO de l’alternativa proposada

| | **Ajuda** | **Perjudica** |
| :--- | :--- | :--- |
| **Origen intern** | **Fortaleses.** Pila *best-of-breed* amb càrrega de treball explícita; MCP com a única via del model; ingesta idempotent i traçable; etiquetes fail-closed; *payload* de Qdrant opac (identificadors + tag, sense text). Codi propi avaluable. | **Febleses.** Un sol desenvolupador; dependència d’APIs (Drive, embeddings); Qdrant i MinIO afegeixen operació; el RAG de recuperació via MCP encara s’ha d’acabar de lligar a eines reals de cerca. |
| **Origen extern** | **Oportunitats.** Telecogresca és un usuari real i accessible; MCP s’està consolidant com a interfície d’agents (2024–2026); el TFG pot servir de cas d’estudi per a altres associacions FIB. | **Amenaces.** Canvis d’API de Google o d’OpenAI; incompatibilitat client/servidor Qdrant (ja observada 1.19 vs 1.9.7); volum Drive més gran del previst; temptació de «deixar el filtre per després» si el prefiltre és lent — d’aquí l’índex de payload sobre `tag`. |

**Per què aquesta alternativa i no `pgvector` tot en un, o un Custom GPT.** Un únic PostgreSQL amb `pgvector` simplificaria l’operació i donaria transaccions ACID entre RBAC i cerca, però l’ANN amb prefiltre de metadades a escala és el *workload* per al qual Qdrant està dissenyat, i barrejar-lo amb el nucli relacional pressiona a relaxar el filtre sota càrrega. Un Custom GPT resol D1 en aparença i agreuja D3 i D4. El TFG tria la pila híbrida *i* la frontera MCP precisament perquè el claim de tesi («RBAC using MCP») sigui defensable: si el protocol s’invocava *després* de recuperar fragments, no carregaria cap decisió d’autorització.

---

## 2. Abast del projecte

### 2.1 Objectiu general i específics

**Objectiu general.** Dissenyar, implementar i avaluar un assistent RAG de confiança per al corpus de Telecogresca, en què tota interrogació d’un model passi per un servidor MCP que aplica RBAC per etiquetes amb prefiltre a Qdrant, ingesta idempotent des de Google Drive (i disseny per a correu), i auditoria completa de crides, incloses les denegades.

**Objectius específics.**

1. **OE-1 — Arquitectura híbrida justificada.** Separar identitat/RBAC/auditoria (PostgreSQL 16), cerca vectorial amb prefiltre (Qdrant) i blobs crus (MinIO), amb esquema i invariants documentats.
2. **OE-2 — Frontera MCP.** Implementar el servidor com a *resource server* OAuth 2.1; publicar eines `rag:search`, `rag:read_document`, `rag:list_sources` (i administració) amb un únic camí d’autorització (`authorize_tool_call`).
3. **OE-3 — Ingesta Drive d’alta fidelitat.** Descobrir i baixar el folder objectiu, extraure text per blocs amb *locators*, excloure deliberadament allò que el document no afirma (instruccions de camp Word, eliminacions ODF), i persistir raw + metadades + vectors de forma idempotent.
4. **OE-4 — Classificació fail-closed.** Resoldre l’etiqueta RBAC per regla de carpeta o per defecte restrictiu (`restricted`); no crear tags en temps d’execució; no reclassificar en silenci.
5. **OE-5 — Qualitat i evidència.** Proves automàtiques de política RBAC, extracció i càrrega entre magatzems; demostració reproductible sobre un subset del Drive real.
6. **OE-6 (desitjable, no crític per tancar el TFG) — Ingesta de correu** via Gmail API / IMAP, i emmascarament PII (Presidio) a la fase d’exposició al model.

**Fora d’abast (explícit).** Interfície web d’usuari final tipus xat (fase posterior); OCR de PDF escanejats; reconciliació de supressions a Drive contra `documents.is_deleted`; emissió de tokens OAuth (es consumeixen, no s’emeten); exposició de blobs MinIO via MCP; ús de l’embedder determinista com a model de producció.

### 2.2 Requisits del sistema

#### 2.2.1 Requisits funcionals

| ID | Requisit | Prioritat | Objectiu |
| :--- | :--- | :--- | :--- |
| **RF-01** | El sistema ha de descobrir recusivament els fitxers d’un folder de Google Drive configurable (`GDRIVE_FOLDER_PATH` / ID). | Alta | OE-3 |
| **RF-02** | Ha de descarregar o exportar cada fitxer suportat (Google Docs/Sheets/Slides, PDF, DOCX, DOC, ODT, RTF, XLSX, TXT/MD/CSV, HTML) conservant els bytes crus. | Alta | OE-3 |
| **RF-03** | L’extracció ha de produir blocs ordenats amb `locator` i `heading`, no un únic string. | Alta | OE-3 |
| **RF-04** | Els formats heretats `.doc` (taula de peces) i `.odt` han d’extreure’s sense convertidor extern; les instruccions de camp i les eliminacions rastrejades no s’indexen. | Alta | OE-3 |
| **RF-05** | Un *run* d’ingesta ha d’escriure `manifest.jsonl`, `extracted/` i `raw/` de manera que un *loader* posterior no depengui de Drive. | Alta | OE-3 |
| **RF-06** | El *loader* ha de persistir raw a MinIO (clau adreçada per contingut), metadades i text de *chunks* a PostgreSQL, i un vector per *chunk* a Qdrant. | Alta | OE-1, OE-3 |
| **RF-07** | La persistència ha de ser idempotent: mateix SHA-256 + mateix model + vectors confirmats ⇒ no reescriure; un document escurçat ha de perdre la cua antiga a Qdrant. | Alta | OE-3 |
| **RF-08** | L’etiqueta d’un document es resol per `--tag`, regles de carpeta o defecte `restricted`; un tag inexistent avorta abans d’escriure. | Alta | OE-4 |
| **RF-09** | El servidor MCP ha d’exposar eines de cerca i lectura de fragments, i recursos no textuals (model RBAC, tags del caller). | Alta | OE-2 |
| **RF-10** | Cada eina ha de passar per autenticació, àmbits, resolució de tags i guarda de prefiltre; tags buits ⇒ denegació abans de Qdrant. | Alta | OE-2 |
| **RF-11** | La cerca ANN ha d’incloure sempre filtre de payload per `tag` (i índex de payload sobre aquest camp). | Alta | OE-2 |
| **RF-12** | `get_document_chunk` (o equivalent) ha de retornar text i *locators* des de PostgreSQL, no des del payload de Qdrant. | Alta | OE-2 |
| **RF-13** | Tota crida, denegada o no, ha de generar un registre d’auditoria atribuïble (eina, client, request id, àmbits, tags, `user_id` o client). | Alta | OE-2, OE-5 |
| **RF-14** | Un administrador ha de poder concedir o revocar tags a rols sense reingestar el corpus. | Mitjana | OE-4 |
| **RF-15** | El sistema ha de poder executar el *pipeline* d’ingesta amb un model d’embeddings explícitament no semàntic per a proves offline, advertint-ne. | Mitjana | OE-5 |
| **RF-16** | Connector de correu (Gmail/IMAP) amb neteja de signatures i respostes citades. | Baixa (OE-6) | OE-6 |
| **RF-17** | Emmascarament PII abans d’enviar context al model. | Baixa (OE-6) | OE-6 |

#### 2.2.2 Requisits no funcionals

| ID | Categoria | Requisit |
| :--- | :--- | :--- |
| **RNF-S1** | Seguretat | Fail-closed: absència de token, d’àmbit, d’usuari actiu o de tags ⇒ denegació. Eines sense política registrada no són públiques per defecte. |
| **RNF-S2** | Seguretat | El token no és font de veritat documental; `users.oauth_subject` → un rol → `role_permissions`. |
| **RNF-S3** | Seguretat | El payload de Qdrant no conté text, títol de secció, nom de fitxer ni carpeta. |
| **RNF-S4** | Seguretat | MinIO no s’exposa per MCP. Secrets (`.env`, JSON OAuth) fora de Git. |
| **RNF-S5** | Privadesa | Minimització: no s’indexa text que el document no afirma; PII en brut només al blob. |
| **RNF-P1** | Rendiment | Prefiltre indexat: el camí segur no ha de ser el camí lent (pressió a treure el filtre). |
| **RNF-P2** | Rendiment | Ingesta per lots amb embeddings per lots i reintents només davant errors transitoris. |
| **RNF-I1** | Integritat | Re-hash dels bytes crus contra el SHA-256 del manifest; desacord ⇒ avortament. |
| **RNF-I2** | Integritat | Ordre d’escriptura bytes → registre (esborra `vectors_indexed_at`) → vectors → marca; un crash deixa el document *stale*. |
| **RNF-M1** | Mantenibilitat | Esquema SQL versionat a `db/init/`; paquets Python sota `backend/` alineats amb Docker. |
| **RNF-M2** | Mantenibilitat | Proves automàtiques de política, extracció i loader; el loader de CLI és prim, la lògica és testable sense argparse. |
| **RNF-O1** | Operació | Tot el *stack* de dades ha de pujar amb `docker compose` en un portàtil de desenvolupament. |
| **RNF-U1** | Usabilitat d’operador | CLI amb `--dry-run`, codis de sortida 0/1/2/3 diferenciats, i documentació d’operador. |
| **RNF-C1** | Compliment | Auditoria append-oriented; denegacions registrades (evidència que l’RBAC ha aguantat). |
| **RNF-L1** | Legal / acadèmic | Fixtures de tercers (p. ex. Apache Tika) amb atribució de llicència. |

### 2.3 Obstacles i riscos inicials

| ID | Risc | Tipus | Prob. | Impacte | Mitigació |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **R-01** | Volum Drive / credencials OAuth (consentiment, compte erroni, quota d’exportació 10 MB). | Tècnic / extern | Alta | Mitjà | Guia d’operador; `--list-only` i `--limit`; service account només si el folder està compartit; no bloquejar el TFG a un *crawl* complet. |
| **R-02** | Formats heretats mal extrets (text esborrat o fórmules indexades). | Tècnic | Alta | Alt | Parsers propis (OLE2 piece table, ODT amb exclusió de `text:tracked-changes`); tests amb fixtures reals; exclusió explícita documentada. |
| **R-03** | Tres magatzems sense transacció distribuïda ⇒ estat a mitges. | Tècnic | Alta | Alt | Marca `vectors_indexed_at`; claus content-addressed; UUIDv5; poda de cua; re-execució com a via de reparació. |
| **R-04** | Prefiltre oblidat o lent ⇒ pressió a desactivar-lo. | Seguretat | Mitjana | Crític | Un sol `authorize_tool_call`; INV-1 amb tags buits = deny; índex de payload `tag`. |
| **R-05** | Payload Qdrant amb text (compromís del port = fuita de corpus). | Seguretat | Mitjana | Alt | Contracte de payload de 5 camps; test que cap token llegible no apareix. |
| **R-06** | Desalineació client/servidor Qdrant o canvi de dimensionalitat. | Tècnic | Mitjana | Mitjà | Fixar versions al compose; negar recrear col·leccions en silenci; col·lecció nova si canvia l’amplada. |
| **R-07** | Contrasenyes `.env` vs volum Postgres ja inicialitzat. | Operació | Alta | Mitjà | Documentar `PG_PASSWORD` (no `POSTGRES_PASSWORD`); `ALTER ROLE` sense esborrar volums; no assumir que canviar `.env` reconfigura el clúster. |
| **R-08** | Cost / absència de clau d’embeddings. | Extern | Mitjana | Mitjà | Model determinista *explícit* i amb *warning*; no seleccionar-lo implícitament. |
| **R-09** | Calendari de TFG (un sol desenvolupador, GEP + implementació + memòria). | Temporal | Alta | Alt | Kanban amb WIP limitat; OE-6 opcional; vertical slice (Drive → loader → una eina MCP) abans d’ampliar fonts. |
| **R-10** | Aprenentatge simultani de MCP SDK v2, OAuth 2.1, Qdrant i OLE2. | Experiència | Alta | Mitjà | Spike per subsistema; proves d’integració contra Postgres real i Qdrant local; no reescriure el que ja funciona. |
| **R-11** | Scope creep (xat web, OCR, multi-tenant). | Gestió | Mitjana | Alt | Fora d’abast escrit a §2.1; canvis només via decisió amb el director. |
| **R-12** | RGPD: tractar actes amb dades de membres. | Legal | Mitjana | Alt | Minimització; tags restrictius per defecte; sense pujar el corpus a un GPT comercial; auditoria. |

---

## 3. Metodologia i rigor

### 3.1 Metodologia de treball

El projecte el desenvolupa una sola persona; un Scrum de *sprint* amb *scrum master* i *product owner* separats seria teatre de procés. El marc adoptat és **Kanban** amb cadència de revisió setmanal amb el director/a (equivalent lleuger al *sprint review*).

Principis operatius:

- **Vertical slices**, no capes aïllades. Cada increment deixa una via demostrable (p. ex. extracció DOC/ODT al manifest; loader idempotent als tres magatzems; guarda MCP amb test d’INV-1).
- **WIP limitat.** No obrir una nova font (correu) mentre l’ingesta Drive + frontera MCP no siguin tancables.
- **Fail-closed per defecte també en gestió:** si un increment no pot preservar INV-1 o INV-3, no es fusiona.
- **Backlog** al GitHub del repositori (issues + *pull requests*), que ja és l’eina de coordinació amb el codi. No s’introdueix Jira/Taiga: duplicaria estat i, amb un sol desenvolupador, no afegeix traçabilitat.

Fites GEP alineades amb el desenvolupament:

| Fita | Contingut tècnic associat |
| :--- | :--- |
| Entrega 1 (aquest document) | Contextualització, abast, requisits, riscos |
| Entrega 2 (planificació) | WBS, calendari, estimació, Gantt |
| Entrega 3 (sostenibilitat / memòria econòmica, segons guia GEP vigent) | Cost d’APIs, energia del *stack*, implicacions RGPD |
| TFG (implementació + memòria) | Pila, ingesta, MCP, avaluació de les invariants |

### 3.2 Gestió del codi i integració

- **Repositori:** GitHub privat `mkons2003/telecogrescalab-secure-rag`.
- **Branques:** `main` estable; branques de treball `cursor/<tema>-<id>` o equivalent temàtic; integració per *pull request* (no *push* directe a `main` com a pràctica habitual). No s’adopta GitFlow complet (`develop`/`release`/`hotfix`): amb un desenvolupador afegeix cerimònia sense branques paral·leles de producció. La regla útil de GitFlow que sí s’aplica és **no barrejar features no relacionades al mateix PR**.
- **Secrets:** `.gitignore` sobre `.env`, `secrets/*.json`, `data/`; només `.env.example` i `.gitkeep`.
- **Qualitat:** `pytest` sota `backend/tests` (RBAC, extracció, loader unitari, loader d’integració que salta si no hi ha DSN). `ruff` amb `src = ["."]` perquè els paquets plans no es classifiquin com a tercers. Les proves d’integració construeixen l’esquema des de `db/init/*.sql`, de manera que les migracions queden exercides.
- **Idempotència com a criteri d’acceptació:** un segon *run* del loader sobre els mateixos artefacts ha de reportar `skipped` i no duplicar punts ni objectes.
- **CI:** en la mesura que el repositori privat ho permeti, `pytest` a cada PR; els tests que necessiten Postgres s’etiqueten o es salten netament.

El rigor no és el nombre d’eines, sinó que **cada invariant de seguretat tingui un test que fallaria si es violés** (prefiltre buit, payload opacs, tag desconegut, cua de document escurçat).

---

## 4. Referències

[1] P. Lewis *et al.*, “Retrieval-augmented generation for knowledge-intensive NLP tasks,” in *Proc. NeurIPS*, 2020.

[2] R. S. Sandhu, E. J. Coyne, H. L. Feinstein, and C. E. Youman, “Role-based access control models,” *IEEE Computer*, vol. 29, no. 2, pp. 38–47, 1996.

[3] Anthropic, “Model Context Protocol specification,” 2024–2026. [En línia]. Disponible: https://modelcontextprotocol.io

[4] M. Jones *et al.*, “Resource Indicators for OAuth 2.0,” RFC 8707, IETF, Feb. 2020.

[5] B. Campbell, J. Bradley, N. Sakimura, and T. Lodderstedt, “OAuth 2.0 Protected Resource Metadata,” RFC 9728, IETF, Apr. 2025.

[6] OWASP, “OWASP Top 10 for Large Language Model Applications,” 2025. [En línia]. Disponible: https://owasp.org/www-project-top-10-for-large-language-model-applications/

[7] European Parliament and Council, “Regulation (EU) 2016/679 (General Data Protection Regulation),” *OJ L 119*, 4 May 2016.

[8] Qdrant, “Qdrant documentation: filtering and payload indexes.” [En línia]. Disponible: https://qdrant.tech/documentation/

[9] Microsoft, “[MS-DOC]: Word (.doc) Binary File Format,” Microsoft Learn.

[10] OASIS, “Open Document Format for Office Applications (OpenDocument) v1.3,” OASIS Standard.

---

## Annex A — Notes per al lliurament GEP

- Completar la fila **Director/a** de la portada abans de dipositar el PDF a Racó.
- La numeració IEEE d’aquest document es pot convertir a APA 7 si el professorat de GEP ho exigeix de manera uniforme al grup.
- Aquest text descriu l’abast del TFG; l’estat d’implementació (ingesta Drive i loader ja funcionals; recuperació MCP pendent de lligar) no redueix els objectius, però s’haurà d’actualitzar a la memòria final amb el que efectivament s’hagi tancat.
- Si GEP demana un límit estricte de pàgines, prioritzar §§1.2, 1.4, 2.1–2.3 i retallar exemples d’implementació de la §1.1.
