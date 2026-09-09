# TelecogRescaLab Secure RAG - Architecture & Development Roadmap

Provide a brief description of the problem, any background context, and what the change accomplishes.
This document serves as the master blueprint and GitHub repository `README.md` for the TelecogRescaLab Secure RAG project. It contains the complete system architecture diagrams and a step-by-step development roadmap to build the system from scratch.

## User Review Required
> [!IMPORTANT]
> Please review the development roadmap (Phase 1 & 2) to confirm if you are ready to start executing these steps. Once you approve, we can begin scaffolding the project structure and writing the code for the Data Ingestion pipeline.

## 1. System Architecture & Technology Stack

The system is built on a **Hybrid Best-of-Breed** database architecture, separating structured metadata/RBAC (PostgreSQL), vector search (Qdrant), and raw object storage (MinIO).

### 1.1 High-Level System Architecture

```mermaid
graph TB
    subgraph "Client Layer"
        FE["Frontend (React/Next.js)"]
    end

    subgraph "Application Layer (FastAPI / Python)"
        API["FastAPI Endpoints"]
        AUTH["Auth & RBAC Module"]
        PII["PII Masker (Presidio)"]
        ORCH["Query Orchestrator"]
        MCP["MCP Client → Claude 3.5"]
    end

    subgraph "Data Ingestion (Worker)"
        ING["Ingestion Worker (Python)"]
        CLEAN["Regex/Rule Cleaners"]
        SPLIT["LangChain Splitter"]
        EMBED["OpenAI Embeddings"]
    end

    subgraph "Data Layer"
        PG["PostgreSQL 16 (Relational Core)"]
        QD["Qdrant (Vector Store)"]
        MINIO["MinIO (Raw Blobs)"]
    end

    FE -->|"HTTPS"| API
    API --> AUTH
    AUTH -->|"Validate & get roles"| PG
    API --> ORCH
    ORCH -->|"Pre-filtered ANN Search"| QD
    ORCH --> PII
    PII -->|"Masked Context"| MCP
    MCP -->|"LLM Response"| PII
    API -->|"Audit Log"| PG

    ING -->|"Clean & Chunk"| CLEAN
    CLEAN --> SPLIT
    SPLIT --> EMBED
    EMBED -->|"Upsert Vectors"| QD
    ING -->|"Store Metadata"| PG
    ING -->|"Store Raw File"| MINIO

    style PG fill:#336791,stroke:#fff,color:#fff
    style QD fill:#DC382C,stroke:#fff,color:#fff
    style MINIO fill:#C72C48,stroke:#fff,color:#fff
```

### 1.2 Data Ingestion Flow (ETL)

```mermaid
graph LR
    subgraph "Data Sources"
        GD["Google Drive API<br>(Minutes)"]
        GM["Gmail API / IMAP<br>(Emails)"]
    end

    subgraph "1. Connect & Extract"
        CON["Fetch Raw Content"]
    end

    subgraph "2. Clean (No LLM)"
        C1["Strip Signatures"]
        C2["Remove Quoted Replies"]
        C3["Normalize Whitespace"]
    end

    subgraph "3. Chunk & Embed"
        CH["Recursive Splitter<br>(384/512 tokens)"]
        EM["OpenAI text-embedding-3-small"]
    end

    subgraph "4. Store"
        S1["MinIO (Raw Data)"]
        S2["Postgres (Metadata/Traceability)"]
        S3["Qdrant (Vectors + RBAC Payload)"]
    end

    GD --> CON
    GM --> CON
    CON --> C1
    CON -.->|"Upload Raw"| S1
    C1 --> C2 --> C3
    C3 --> CH --> EM
    EM --> S3
    EM --> S2
```

### 1.3 Technology Stack Mapping

| Layer | Technologies | Purpose |
| :--- | :--- | :--- |
| **Relational DB** | `PostgreSQL 16`, `psycopg3` | Users, Roles, RBAC, Document Registry, Audit Logs |
| **Vector DB** | `Qdrant`, `qdrant-client` | Vector chunks, Metadata pre-filtering for RBAC |
| **Object Storage** | `MinIO`, `boto3` | Raw PDF, DOCX, and EML blob storage |
| **API Backend** | `FastAPI`, `Pydantic` | Query endpoints, Authentication, Orchestration |
| **Data Ingestion** | `google-api-python-client`, `imapclient` | Source connectors (Drive, Gmail) |
| **Document Parsing**| `pdfplumber`, `python-docx`, `beautifulsoup4`| Extracting text from raw formats |
| **Data Cleaning** | `re`, `langdetect`, `chardet` | Deterministic noise removal (signatures, threads) |
| **Chunking** | `langchain-text-splitters`, `tiktoken` | Semantic token-aware splitting |
| **Embeddings** | `openai` (text-embedding-3-small) | 1536-dimensional dense vectors |
| **Infrastructure** | `Docker`, `docker-compose` | Local development environment |

---

## 2. Step-by-Step Development Roadmap

We will build the system iteratively, starting from the foundation and moving upwards. 

### Phase 1: Infrastructure & Environment Setup (Recommended Next Step)
1. **Repository Initialization**: Initialize a Git repository with standard Python `.gitignore`.
2. **Secrets Management**: Create a `.env` template and set up the `secrets/` directory for Google Service Account credentials.
3. **Docker Compose Stack**: Write the `docker-compose.yml` for PostgreSQL, Qdrant, and MinIO.
4. **Database Migrations**: Write the raw SQL scripts (`db/init/*.sql`) to initialize the PostgreSQL schema (users, roles, documents, chunks, audit_logs, email_metadata).

### Phase 2: Data Ingestion Pipeline (ETL)
1. **Project Scaffolding**: Create the Python backend structure (`backend/ingestion/`).
2. **MinIO & PostgreSQL Clients**: Implement basic wrappers to upload blobs to MinIO and insert metadata records into PostgreSQL.
3. **Cleaning Pipeline (`cleaners/`)**:
   - Implement regex rules for stripping email signatures and quoted replies.
   - Implement Google Drive artifact removal (page numbers, watermarks).
4. **Chunking & Embedding (`chunking/` & `embedding/`)**:
   - Configure LangChain `RecursiveCharacterTextSplitter`.
   - Integrate OpenAI embedding API with retry logic (`tenacity`).
5. **Source Connectors (`connectors/`)**:
   - Build the Google Drive API connector (discovery, filtering, exporting).
   - Build the Gmail API connector (fetching threads, parsing MIME).
6. **Ingestion Orchestrator**: Tie the connectors, cleaners, chunkers, and DB clients together in the main worker script.

### Phase 3: Continuous Sync & Automation
1. **CRON Polling**: Implement `apscheduler` to run ingestion jobs periodically (e.g., every 15 minutes).
2. **Deduplication Logic**: Ensure the ingestion is idempotent using SHA-256 hashes and Message-IDs.
3. *(Optional for Prod)* **Webhooks**: Set up Google Drive and Gmail push notifications.

### Phase 4: MCP Boundary, Query Pipeline & Security

> The MCP layer is scaffolded in `backend/mcp_server/` and specified in [`docs/mcp_architecture.md`](docs/mcp_architecture.md). This system is an MCP **server**; the LLM host is the client.

1. **MCP Resource Server**: Wire the token verifier to the identity provider and publish tools/resources over Streamable HTTP.
2. **Auth & RBAC**: Resolve `allowed_tags` per call from PostgreSQL via `v_user_allowed_tags`, checked independently of token scopes.
3. **Secure Qdrant Retrieval**: Implement the search logic that *injects the RBAC filter* before ANN traversal, and deny when the filter is empty.
4. **PII Masking**: Integrate `Microsoft Presidio` to anonymize chunks before they leave the server.
5. **FastAPI Scaffolding**: Create the `backend/app/` structure for the human-facing web API (separate surface from MCP).
6. **De-anonymization & Audit**: Map masked entities back to original values, and record every tool call (allowed or denied) in `audit_logs`.

### Phase 5: Frontend Interface
1. **React/Next.js Setup**: Initialize the web application.
2. **UI Design**: Build a chat-like interface.
3. **Citation Rendering**: Design the UI cards that display the clickable `source_uri` (Google Drive / Gmail links) parsed directly from the Qdrant payload.
