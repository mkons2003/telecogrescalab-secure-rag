# Diagrames del projecte

Tots els diagrames són Mermaid: GitHub, Cursor i VS Code els dibuixen directament.
Les versions SVG, PNG i una pàgina HTML amb tots ells es generen amb:

```powershell
python docs\diagrams\render.py
```

i queden a `docs/diagrams/export/`. Cada bloc va precedit d'un comentari
`<!-- diagram: nom -->`, que és el nom del fitxer exportat.

Convenció: el que està **implementat** es dibuixa amb línia contínua; el que està
**planificat** (correu, stage, web de proves) amb línia discontínua i en gris.

---

## 1. Arquitectura general

Visió de conjunt: d'on surten les dades, on es guarden i per on passa qualsevol
pregunta. El servidor MCP és l'únic camí entre un model i les dades.

<!-- diagram: 01-arquitectura -->
```mermaid
flowchart LR
    classDef planned fill:#f3f3f3,stroke:#999,stroke-dasharray:5 5,color:#666
    classDef store fill:#e8f0fe,stroke:#3367d6
    classDef boundary fill:#fff4e5,stroke:#e8710a

    subgraph SRC["Fonts"]
        GD["Google Drive<br/>TFG/TELECOGRESCA-RAG"]
        GM["Gmail / Workspace<br/>històric .mbox + diari"]:::planned
    end

    subgraph ING["Ingesta · backend/ingestion"]
        DISC["GDriveClient<br/>descobriment i descàrrega"]
        EXT["Extractors<br/>PDF · DOC · DOCX · ODT · XLSX · TXT · HTML"]
        PII["Redacció de DNI/NIE"]
        ART["Artefactes locals<br/>data/ingestion_test"]
        CLS["Classificació<br/>secció · totgresca · restricted"]
        CH["Fragmentació<br/>256 tokens, solapament 24"]
        EMB["Embeddings<br/>dense 1536 + BM25"]
        LOAD["Carregador idempotent"]
        MAIL["Extractor de correu<br/>fil · citacions · signatures · adjunts"]:::planned
    end

    subgraph DATA["Dades"]
        MINIO[("MinIO<br/>blobs crus")]:::store
        PG[("PostgreSQL 16<br/>registre · RBAC · auditoria")]:::store
        QD[("Qdrant<br/>vectors · payload opac")]:::store
    end

    subgraph MCP["Servidor MCP · backend/mcp_server"]
        VER["Verificació del token"]:::boundary
        GUARD["authorize_tool_call<br/>scopes · etiquetes · prefiltre"]:::boundary
        TOOLS["Eines<br/>search · ask · get_chunk · metadata · tags"]
        AUD["Auditoria"]
    end

    subgraph CLI["Clients MCP"]
        ASK["ask.py<br/>Bearer role:secció"]
        HOST["Amfitrió LLM<br/>Claude · agents"]
        WEB["Web de stage<br/>login Google + valoració"]:::planned
    end

    OAI["OpenAI<br/>embeddings · gpt-4o-mini"]

    GD --> DISC --> EXT --> PII --> ART
    ART --> CLS --> CH --> EMB --> LOAD
    GM -.-> MAIL -.-> PII
    LOAD --> MINIO
    LOAD --> PG
    LOAD --> QD
    EMB --- OAI

    ASK --> VER
    HOST --> VER
    WEB -.-> VER
    VER --> GUARD --> TOOLS
    GUARD -- "grants per crida" --> PG
    TOOLS -- "cerca prefiltrada" --> QD
    TOOLS -- "re-check + text" --> PG
    TOOLS -- "resposta" --- OAI
    TOOLS --> AUD --> PG
```

---

## 2. Eines i tecnologies

Quina biblioteca o servei fa cada feina, agrupat per capa.

<!-- diagram: 02-eines -->
```mermaid
flowchart LR
    classDef planned fill:#f3f3f3,stroke:#999,stroke-dasharray:5 5,color:#666

    subgraph INFRA["Infraestructura"]
        direction LR
        DOCKER["Docker Compose"]
        PY["Python 3.13"]
        PYTEST["pytest"]
        CADDY["Caddy · HTTPS<br/>stage"]:::planned
        VPS["Servidor UE<br/>stage"]:::planned
    end

    subgraph CONN["Connectors"]
        direction LR
        GAPI["google-api-python-client<br/>google-auth · oauthlib"]
        GMAIL["Gmail API<br/>delegació de domini"]:::planned
        MBOX["mailbox · email<br/>.mbox de Takeout"]:::planned
    end

    subgraph PARSE["Extracció i neteja"]
        direction LR
        PDF["pdfplumber"]
        DOCX["python-docx"]
        DOC["olefile<br/>.doc antic"]
        XLS["openpyxl · xlrd · pandas"]
        HTML["beautifulsoup4 · lxml"]
        RE["re<br/>DNI · signatures · citacions"]
    end

    subgraph NLP["Fragmentació i vectors"]
        direction LR
        TIK["tiktoken"]
        OAIE["OpenAI<br/>text-embedding-3-small"]
        TEN["tenacity<br/>reintents"]
        BM25["BM25 propi<br/>hash CRC-32"]
    end

    subgraph STORE["Emmagatzematge"]
        direction LR
        PSY["psycopg 3 → PostgreSQL 16"]
        QCL["qdrant-client → Qdrant 1.15"]
        BOTO["boto3 → MinIO"]
    end

    subgraph RAG["Recuperació i resposta"]
        direction LR
        RRF["Qdrant RRF<br/>dense + BM25, top 50"]
        FR["FlashRank<br/>ms-marco-MiniLM-L-12-v2, top 10"]
        GPT["OpenAI gpt-4o-mini"]
    end

    subgraph SEC["Frontera MCP i seguretat"]
        direction LR
        MCPSDK["mcp SDK v2<br/>Streamable HTTP"]
        OAUTH["OAuth 2.1 resource server<br/>RFC 7662 · 8707 · 9728"]
        KC["Keycloak<br/>producció"]:::planned
        GLOGIN["Google Sign-In<br/>stage"]:::planned
        PYD["pydantic · pydantic-settings"]
    end

    INFRA ~~~ CONN --> PARSE --> NLP --> STORE --> RAG --> SEC
```

---

## 3. Diagrama de classes · ingesta

Les estructures que viatgen de Drive fins als tres magatzems. Gairebé totes són
`dataclass(frozen=True)`: un cop creades no es modifiquen.

<!-- diagram: 03-classes-ingesta -->
```mermaid
classDiagram
    direction LR

    class GDriveClient {
        +resolve_folder_path(path) DriveFolder
        +walk(folder) Iterator~DriveFile~
        +download(drive_file) DownloadedFile
    }
    class DriveFolder {
        +str id
        +str name
        +str path
    }
    class DriveFile {
        +str id
        +str name
        +str mime_type
        +str modified_time
        +str md5_checksum
        +tuple breadcrumbs
        +folder_path() str
        +source_uri() str
        +is_google_native() bool
    }
    class DownloadedFile {
        +DriveFile file
        +bytes content
        +str effective_mime_type
        +str export_mime_type
        +str sha256
        +suggested_filename() str
    }
    class TextBlock {
        +int order
        +str text
        +dict locator
        +str heading
        +char_count() int
    }
    class ExtractedDocument {
        +tuple~TextBlock~ blocks
        +str backend
        +tuple warnings
        +text() str
    }
    class IngestionRecord {
        +dict source
        +dict extraction
        +tuple blocks
        +as_dict() dict
    }
    class Artifact {
        +dict source
        +dict extraction
        +tuple blocks
        +Path raw_path
        +external_id() str
        +sha256() str
        +filename() str
    }
    class TagPolicy {
        +str default_tag
        +tuple rules
        +str override
        +str corpus_root
        +candidate_tags() frozenset
        +resolve(folder_path, filename, headings) str
    }
    class Classification {
        +str tag
        +str section
        +str reason
        +bool is_totgresca
    }
    class Chunk {
        +int index
        +str text
        +int token_count
        +str heading
        +tuple locators
        +tuple block_orders
    }
    class Embedder {
        <<Protocol>>
        +str model
        +embed(texts) list
    }
    class OpenAIEmbedder {
        +embed(texts) list
    }
    class DeterministicEmbedder {
        +embed(texts) list
    }
    class SparseVector {
        +tuple~int~ indices
        +tuple~float~ values
    }
    class LoadContext {
        +RawObjectStore store
        +Any vector_client
        +str collection
        +Embedder embedder
        +TagPolicy policy
        +int source_id
        +bool force
        +bool reclassify
        +int upsert_batch_size
    }
    class LoadReport {
        +int discovered
        +int loaded
        +int skipped
        +int failed
        +int chunks
        +record(row)
        +errors() list
    }
    class DocumentState {
        +UUID document_id
        +str file_hash_sha256
        +str embedding_model
        +datetime vectors_indexed_at
        +str tag_name
        +int chunk_count
    }
    class ChunkRow {
        +UUID chunk_id
        +int chunk_index
        +str text
        +int token_count
        +tuple source_locators
        +UUID qdrant_point_id
        +int tag_id
    }
    class VectorPoint {
        +str point_id
        +list vector
        +dict payload
        +SparseVector sparse
    }
    class RawObjectStore {
        +ensure_bucket()
        +exists(key) bool
        +put_if_absent(key, data)
    }

    GDriveClient ..> DriveFolder : resol
    GDriveClient ..> DriveFile : descobreix
    GDriveClient ..> DownloadedFile : baixa
    DownloadedFile *-- DriveFile
    ExtractedDocument *-- "1..*" TextBlock
    IngestionRecord ..> DownloadedFile : es construeix de
    IngestionRecord ..> ExtractedDocument : es construeix de
    IngestionRecord ..> Artifact : s'escriu a disc com
    TagPolicy ..> Classification : usa classify()
    Artifact ..> Chunk : chunk_blocks()
    OpenAIEmbedder ..|> Embedder
    DeterministicEmbedder ..|> Embedder
    LoadContext o-- RawObjectStore
    LoadContext o-- Embedder
    LoadContext o-- TagPolicy
    LoadContext ..> LoadReport : omple
    Chunk ..> ChunkRow : PostgreSQL
    Chunk ..> VectorPoint : Qdrant
    VectorPoint o-- SparseVector
    DocumentState ..> LoadContext : decideix si es salta
```

---

## 4. Diagrama de classes · servidor MCP i RBAC

Com es converteix un token en una decisió d'accés. `guard.authorize_tool_call`
és l'única porta: cap eina pot autoritzar-se d'una altra manera.

<!-- diagram: 04-classes-mcp -->
```mermaid
classDiagram
    direction LR

    class MCPServer {
        <<SDK mcp>>
        +tool()
        +resource(uri)
        +run(transport)
    }
    class TokenVerifier {
        <<SDK mcp>>
        +verify_token(token) AccessToken
    }
    class AccessToken {
        <<SDK mcp>>
        +str token
        +str client_id
        +list scopes
        +str subject
        +str resource
        +int expires_at
    }
    class IntrospectionTokenVerifier {
        -str introspection_endpoint
        -str resource_url
        +verify_token(token) AccessToken
        -matching_audience(aud) str
    }
    class LocalRoleTokenVerifier {
        -TokenVerifier inner
        -str resource_url
        +verify_token(token) AccessToken
    }
    class MCPSettings {
        +str resource_server_url
        +str oauth_issuer_url
        +str oauth_introspection_endpoint
        +bool allow_unauthenticated_stdio
        +bool allow_local_role_tokens
    }
    class Settings {
        +str postgres_host
        +str qdrant_host
        +str embedding_model
        +int retrieval_candidates
    }
    class StackClients {
        +Settings settings
        +Any qdrant
        +Any pg_pool
        +Any rerank_score_fn
    }
    class Principal {
        +str subject
        +str client_id
        +frozenset scopes
        +int user_id
        +str role_name
        +tuple allowed_tags
        +bool sees_all
        +has_scopes(required) bool
    }
    class AuthorizedCall {
        +Principal principal
        +str tool_name
        +str request_id
    }
    class ToolError {
        <<SDK mcp>>
    }
    class AuthorizationError
    class ToolCallAudit {
        +str mcp_tool_name
        +str mcp_request_id
        +str mcp_client_id
        +tuple granted_scopes
        +tuple allowed_tags
        +int user_id
        +str response_status
        +str query_text
        +str response_text
        +tuple chunks_returned
        +str conversation_id
        +datetime created_at
    }
    class scopes {
        <<mòdul>>
        +TOOL_SCOPES dict
        +BASELINE_SCOPES tuple
        +required_scopes(tool) tuple
    }
    class policy {
        <<mòdul>>
        +current_access_token() AccessToken
        +require_scopes(principal, tool)
        +assert_pre_filter(principal, tool) tuple
    }
    class guard {
        <<mòdul>>
        +authorize_tool_call(ctx, tool) AuthorizedCall
    }
    class knowledge {
        <<mòdul>>
        +search_authorized(query, allowed_tags) list
        +load_pinned_chunks(ids, allowed_tags) list
        +generate_answer(query, chunks) str
    }

    IntrospectionTokenVerifier --|> TokenVerifier
    LocalRoleTokenVerifier --|> TokenVerifier
    LocalRoleTokenVerifier o-- TokenVerifier : delega JWT
    TokenVerifier ..> AccessToken : retorna
    MCPServer o-- TokenVerifier
    MCPServer o-- StackClients : lifespan
    StackClients o-- Settings
    AuthorizationError --|> ToolError
    guard ..> policy
    guard ..> Principal : resolve_principal()
    policy ..> scopes
    policy ..> AuthorizationError : llença
    guard ..> AuthorizedCall : retorna
    AuthorizedCall *-- Principal
    guard ..> ToolCallAudit : denegacions
    knowledge ..> Principal : allowed_tags
    ToolCallAudit ..> Principal : es construeix de
```

---

## 5. Model de dades (PostgreSQL)

Taules de `db/init/001` a `006`. `v_user_allowed_tags` és la vista que el
servidor MCP llegeix a cada crida.

<!-- diagram: 05-model-dades -->
```mermaid
erDiagram
    roles ||--o{ users : "rol principal"
    roles ||--o{ user_roles : "membres"
    users ||--o{ user_roles : "pertinences"
    roles ||--o{ role_permissions : "concedeix"
    document_tags ||--o{ role_permissions : "etiquetes concedides"
    roles ||--o{ role_mcp_scopes : "té"
    mcp_scopes ||--o{ role_mcp_scopes : "assignat a"
    document_tags ||--o{ documents : "classifica"
    documents ||--o{ document_chunks : "es fragmenta en"
    document_tags ||--o{ document_chunks : "còpia de l'etiqueta"
    documents ||--o| email_metadata : "si és correu"
    data_sources ||--o{ documents : "origen"
    data_sources ||--o{ ingestion_jobs : "execucions"
    ingestion_jobs ||--o{ documents : "carregat per"
    users ||--o{ audit_logs : "pregunta"
    mcp_clients ||--o{ audit_logs : "client"

    roles {
        int role_id PK
        varchar role_name UK
        bool sees_all
    }
    users {
        int user_id PK
        varchar email UK
        int role_id FK
        varchar oauth_subject UK
        bool is_active
    }
    user_roles {
        int user_id PK
        int role_id PK
    }
    document_tags {
        int tag_id PK
        varchar tag_name UK
    }
    role_permissions {
        int role_id PK
        int tag_id PK
    }
    mcp_scopes {
        varchar scope_name PK
    }
    role_mcp_scopes {
        int role_id PK
        varchar scope_name PK
    }
    mcp_clients {
        varchar client_id PK
        bool is_active
    }
    documents {
        uuid document_id PK
        varchar source_type
        varchar external_id
        int tag_id FK
        varchar file_hash_sha256
        text minio_key
        timestamptz vectors_indexed_at
        bool is_deleted
    }
    document_chunks {
        uuid chunk_id PK
        uuid document_id FK
        int chunk_index
        text chunk_text
        int tag_id FK
        uuid qdrant_point_id UK
        jsonb source_locators
    }
    email_metadata {
        uuid document_id PK
        varchar message_id UK
        varchar thread_id
        varchar sender_email
        text_array recipients
        timestamptz sent_at
    }
    data_sources {
        int source_id PK
        varchar source_type
        text sync_cursor
    }
    ingestion_jobs {
        uuid job_id PK
        int source_id FK
        varchar status
    }
    audit_logs {
        bigint log_id PK
        int user_id FK
        varchar mcp_tool_name
        varchar mcp_client_id
        text_array granted_scopes
        text_array allowed_tags
        text query_text
        text response_text
        uuid_array chunks_returned
        varchar response_status
        varchar conversation_id
        int conversation_turn
    }
```

---

## 6. Flux d'ingesta de Drive

Dos scripts separats perquè l'extracció es pugui revisar abans de tocar cap
base de dades. L'ordre MinIO → PostgreSQL → Qdrant → marca fa que una caiguda a
mig camí es repari sola a la següent execució.

<!-- diagram: 06-flux-ingesta -->
```mermaid
flowchart TB
    subgraph S1["test_gdrive_ingestion.py · sense bases de dades"]
        A1["Resoldre la carpeta arrel"] --> A2["Recórrer subcarpetes<br/>breadcrumbs = camí"]
        A2 --> A3{"Format suportat?"}
        A3 -- no --> A3x["Saltat i anotat<br/>al manifest"]
        A3 -- sí --> A4["Baixar o exportar<br/>+ SHA-256"]
        A4 --> A5["Extreure blocs<br/>amb localitzador"]
        A5 --> A6["Redactar DNI/NIE"]
        A6 --> A7["Escriure artefacte<br/>raw + extracted/*.json"]
    end

    subgraph S2["load_ingested_data.py · càrrega idempotent"]
        B1["Llegir artefacte<br/>verificar hash"] --> B2{"Mateix hash, mateix model<br/>i vectors confirmats?"}
        B2 -- sí --> B2x["Saltat"]
        B2 -- no --> B3["Classificar<br/>secció · totgresca · restricted"]
        B3 --> B4["Fragmentar<br/>256 tokens, prefix de fitxer"]
        B4 --> B5["1 · MinIO<br/>clau per hash, si no hi és"]
        B5 --> B6["2 · PostgreSQL en una transacció<br/>document + chunks, marca a NULL"]
        B6 --> B7["3 · Qdrant<br/>dense + BM25, lots de 100<br/>i esborrar punts sobrants"]
        B7 --> B8["4 · Marca vectors_indexed_at"]
        B8 --> B9["Sembrar rols de secció<br/>i usuaris role:secció"]
    end

    A7 --> B1
    B6 -. "si falla Qdrant, la marca queda NULL<br/>i la propera execució ho refà" .-> B1
```

---

## 7. Flux d'una pregunta (`ask_knowledge_base`)

Del moment que algú escriu una pregunta fins que rep la resposta amb fonts.
Cada pas que toca dades torna a comprovar les etiquetes del rol.

<!-- diagram: 07-flux-pregunta -->
```mermaid
sequenceDiagram
    autonumber
    actor U as Usuari
    participant C as Client MCP<br/>(ask.py / web)
    participant S as Servidor MCP
    participant V as TokenVerifier
    participant G as guard
    participant PG as PostgreSQL
    participant QD as Qdrant
    participant FR as FlashRank
    participant AI as OpenAI

    U->>C: pregunta + rol
    C->>S: tools/call ask_knowledge_base<br/>Authorization: Bearer ...
    S->>V: verify_token
    V-->>S: AccessToken (sub, scopes, audiència)
    S->>G: authorize_tool_call
    G->>G: scopes del token ⊇ scopes de l'eina?
    G->>PG: v_user_allowed_tags WHERE oauth_subject = sub
    PG-->>G: rol, allowed_tags, sees_all
    alt sense token, sense scope, sense usuari o sense etiquetes
        G->>PG: audit_logs (denied)
        G-->>C: AuthorizationError llegible
    else autoritzat
        G-->>S: AuthorizedCall(Principal)
        S->>AI: embedding de la pregunta
        S->>QD: dense + BM25, RRF top 50<br/>filtre tag MatchAny(allowed_tags)
        QD-->>S: ids de chunk (sense text)
        S->>PG: authorized_chunks(ids, allowed_tags)
        PG-->>S: text només dels chunks permesos
        opt seguiment del fil
            S->>PG: chunks del torn anterior, revalidats
        end
        S->>FR: rerank 50 → 10
        S->>AI: gpt-4o-mini amb els 10 fragments
        AI-->>S: resposta amb cites
        S->>PG: audit_logs (pregunta, resposta, chunks, etiquetes)
        S-->>C: resposta + fonts + conversation_id
        C-->>U: resposta i fitxers citats
    end
```

---

## 8. Decisió d'autorització

Els quatre controls en l'ordre en què s'apliquen. Qualsevol "no" acaba la crida
i deixa una fila d'auditoria.

<!-- diagram: 08-autoritzacio -->
```mermaid
flowchart TD
    START(["Crida a una eina"]) --> T{"Hi ha token<br/>verificat?"}
    T -- no --> T2{"Flag local<br/>stdio actiu?"}
    T2 -- no --> D1["Denegat<br/>401 / no autenticat"]
    T2 -- sí --> DEV["Token local-dev<br/>amb MCP_DEV_SUBJECT"]
    T -- sí --> AUD{"Audiència =<br/>aquest servidor?"}
    AUD -- no --> D0["Rebutjat a la verificació"]
    AUD -- sí --> SC
    DEV --> SC{"Scopes del token<br/>cobreixen l'eina?"}
    SC -- "eina sense política" --> D2["KeyError<br/>no és pública per defecte"]
    SC -- no --> D3["Denegat<br/>falta scope"]
    SC -- sí --> U{"sub lligat a un<br/>usuari actiu?"}
    U -- no --> D4["Denegat<br/>subjecte desconegut"]
    U -- sí --> TG{"L'eina exposa<br/>contingut?"}
    TG -- no --> OK1["Autoritzat<br/>list_accessible_tags, ingesta"]
    TG -- sí --> E{"allowed_tags<br/>buit?"}
    E -- sí --> D5["Denegat abans de Qdrant<br/>INV-1"]
    E -- no --> OK2["Autoritzat<br/>filtre MatchAny(allowed_tags)"]

    D1 & D3 & D4 & D5 --> LOG[("audit_logs<br/>response_status = denied")]
    OK2 --> LOG2[("audit_logs<br/>success / filtered_empty")]
```

---

## 9. Qui veu què

Les regles d'etiquetes, de Drive i (planificat) de correu, i com es tradueixen
en visibilitat per rol.

<!-- diagram: 09-visibilitat -->
```mermaid
flowchart LR
    classDef planned fill:#f3f3f3,stroke:#999,stroke-dasharray:5 5,color:#666
    classDef tag fill:#e6f4ea,stroke:#188038

    subgraph ORIGEN["Com s'etiqueta"]
        F1["Carpeta de primer nivell<br/>Catering/… → catering"]
        F2["Actes de Totgresca<br/>camí, nom o títol"]
        F3["No es pot col·locar"]
        M1["Correu: secció remitent<br/>+ seccions destinatàries"]:::planned
        M2["Correu a totgresca@"]:::planned
        M3["Correu només a junta@"]:::planned
        M4["Adjunt ja a Drive<br/>unió d'etiquetes"]:::planned
    end

    subgraph TAGS["Etiquetes"]
        TS["catering, finances,<br/>marqueting, …"]:::tag
        TT["totgresca"]:::tag
        TJ["junta"]:::tag
        TR["restricted"]:::tag
    end

    subgraph ROLS["Rols"]
        RS["Rol de secció<br/>la seva etiqueta + totgresca"]
        RJ["junta<br/>sees_all: totes les etiquetes"]
    end

    F1 --> TS
    F2 --> TT
    F3 --> TR
    M1 -.-> TS
    M2 -.-> TT
    M3 -.-> TJ
    M4 -.-> TS

    TS -- "només la pròpia" --> RS
    TT --> RS
    TS --> RJ
    TT --> RJ
    TJ --> RJ
    TR --> RJ
```

---

## 10. Ingesta de correu (planificat)

Disseny acordat, encara sense implementar. Comparteix el carregador i les
etiquetes múltiples amb Drive.

<!-- diagram: 10-flux-correu -->
```mermaid
flowchart TB
    classDef planned fill:#f3f3f3,stroke:#999,stroke-dasharray:5 5,color:#666

    subgraph IN["Entrades"]
        H["Històric<br/>Takeout .mbox"]:::planned
        L["Bústies vives<br/>Gmail API, delegació de domini"]:::planned
        CUR[("data_sources.sync_cursor<br/>historyId per bústia")]:::planned
    end

    subgraph PROC["Processament per missatge"]
        P1{"Message-ID<br/>ja ingestat?"}:::planned
        P1u["Unir etiquetes<br/>d'aquesta còpia"]:::planned
        P2["Reconstruir fil<br/>In-Reply-To · References"]:::planned
        P3["Separar text citat<br/>→ context de la resposta"]:::planned
        P4["Treure signatura<br/>→ nom, correu, càrrec, dates"]:::planned
        P5["Etiquetar<br/>taula d'adreces → seccions"]:::planned
        P6["Redactar DNI"]:::planned
        P7["Fragment amb prefix<br/>assumpte · remitent · data · adjunts"]:::planned
    end

    subgraph ATT["Adjunts"]
        A1{"Mateix hash o mateix<br/>text que un document?"}:::planned
        A2["Només enllaç correu ↔ document<br/>+ etiquetes del correu"]:::planned
        A3["Document nou<br/>extractors de Drive"]:::planned
        A4["Massa gran:<br/>només nom i mida"]:::planned
    end

    LOAD["Carregador idempotent<br/>MinIO → PostgreSQL → Qdrant"]
    PEOPLE[("persones<br/>nom · càrrec · primer/últim cop")]:::planned

    H -.-> P1
    L -.-> P1
    CUR -.-> L
    P1 -. sí .-> P1u
    P1 -. no .-> P2 -.-> P3 -.-> P4 -.-> P5 -.-> P6 -.-> P7 -.-> LOAD
    P4 -.-> PEOPLE
    P2 -.-> A1
    A1 -. sí .-> A2 -.-> LOAD
    A1 -. no .-> A3 -.-> LOAD
    A1 -. "> límit" .-> A4
```

---

## 11. Stage i valoració (planificat)

Entorn separat, amb corpus triat, on els membres proven el sistema amb el rol que
vulguin i valoren cada resposta.

<!-- diagram: 11-stage -->
```mermaid
flowchart LR
    classDef planned fill:#f3f3f3,stroke:#999,stroke-dasharray:5 5,color:#666
    classDef internal fill:#e8f0fe,stroke:#3367d6

    T(["Membre de l'associació"])

    subgraph VPS["Servidor de stage · UE"]
        CAD["Caddy<br/>únic port públic · HTTPS"]:::planned
        subgraph NET["Xarxa interna Docker · sense ports publicats"]
            WEB["Web de proves<br/>login Google · selector de rol"]:::planned
            MCP["Servidor MCP<br/>només tokens signats per la web"]:::internal
            PG[("PostgreSQL<br/>auditoria + valoracions")]:::internal
            QD[("Qdrant")]:::internal
            MN[("MinIO")]:::internal
        end
    end

    G["Google<br/>domini telecogresca.com"]
    CORP["Corpus de stage<br/>carpeta Drive triada<br/>+ correus antics"]:::planned

    T -- "HTTPS" --> CAD --> WEB
    WEB -- "verificar identitat i domini" --> G
    WEB -- "token signat<br/>tester · rol · caducitat" --> MCP
    MCP --> PG
    MCP --> QD
    CORP -. "càrrega" .-> PG
    CORP -.-> QD
    CORP -.-> MN

    WEB -- "valoració" --> MCP

    subgraph VAL["Valoració de cada resposta"]
        V1["Correcta"]
        V2["Incorrecta · error greu"]
        V3["Incompleta · error lleu"]
        V4["No ho sabia · no penalitza"]
        V5["He vist info que el rol no hauria de veure<br/>error de seguretat"]
    end
    WEB --- VAL
```
