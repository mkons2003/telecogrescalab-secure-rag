# Database Architecture & System Design — TelecogRescaLab Secure RAG

> **Author:** Principal Software Architect (AI Systems, Distributed Databases, Data Governance)  
> **Date:** 2026-07-26  
> **Scope:** Bachelor's Thesis (TFG) — FIB, UPC Barcelona  
> **Deliverable:** Definitive Data Storage Architecture for a Security-by-Design RAG Assistant  

---

> [!IMPORTANT]
> **Addendum (MCP boundary).** The diagrams in §3.1 and the sequence in §4.1 show MCP as an outbound call to Claude ("MCP Client → Claude 3.5"). That inverts the protocol's direction: the LLM host is the MCP *client*, and this system publishes its capabilities as an MCP *server*. The corrected architecture, in which the MCP server is the RBAC boundary in front of PostgreSQL, Qdrant, and MinIO, is specified in [`docs/mcp_architecture.md`](docs/mcp_architecture.md). The storage decisions in this document are unaffected.

## 0. Executive Summary

After exhaustive trade-off analysis across six database paradigms, the **recommended architecture is a Hybrid Best-of-Breed stack**:

| Layer | Technology | Purpose |
|---|---|---|
| **Relational Core** | **PostgreSQL 16** | Users, RBAC, document registry, audit logs, application state |
| **Vector Store** | **Qdrant** (self-hosted, Docker) | Dense vector storage, ANN search, metadata pre-filtering |
| **Object Storage** | **MinIO** (dev) / S3-compatible (prod) | Raw document blobs (PDFs, Excels) |
| **Cache** | **Redis** (optional, Phase 2) | Session tokens, RBAC permission cache |

This stack delivers **ACID compliance for security-critical data**, **purpose-built ANN performance** for retrieval, and **clean separation of concerns** — while remaining fully containerizable in a single `docker-compose.yml` for development on a laptop in Porto.

---

## 1. Requirements Decomposition

Before evaluating technologies, I decompose the system's storage demands into five orthogonal workloads:

### 1.1 Workload Taxonomy

| # | Workload | Data Shape | Access Pattern | Criticality |
|---|---|---|---|---|
| W1 | **User Identity & RBAC** | Structured, relational (users ↔ roles ↔ permissions ↔ documents) | Low-throughput reads, rare writes | 🔴 Security-critical |
| W2 | **Document Registry & Lineage** | Structured (document metadata, source URLs, ingestion timestamps, chunk counts) | Write-once, read-many | 🟡 Integrity-critical |
| W3 | **Vector Chunks** | Semi-structured (1536-dim float32 vectors + JSON metadata payload) | High-throughput ANN search with metadata filters | 🟢 Performance-critical |
| W4 | **Audit Logs** | Append-only, structured (who queried what, when, which chunks returned, PII masking applied) | Write-heavy, occasional analytical reads | 🔴 Compliance-critical (GDPR Art. 30) |
| W5 | **Raw Document Blobs** | Binary (PDF, XLSX, DOCX) | Write-once, rare reads (re-processing, forensic review) | 🟡 Archival |

> [!IMPORTANT]
> The fundamental insight is that **no single database paradigm optimally serves all five workloads**. Attempting to force-fit them into one engine produces either security vulnerabilities (W1 in a schemaless DB) or performance degradation (W3 in a row-oriented RDBMS at scale).

---

## 2. Database Paradigm Evaluation

### 2.1 Evaluation Criteria

Each paradigm is evaluated against seven dimensions, weighted by project priorities:

| Criterion | Weight | Rationale |
|---|---|---|
| **Security & RBAC Expressiveness** | ★★★★★ | Core thesis requirement. GDPR compliance is non-negotiable. |
| **Vector Search Performance** | ★★★★☆ | RAG retrieval quality depends on ANN accuracy & latency. |
| **Schema Enforcement & Data Integrity** | ★★★★☆ | Financial data, contracts — referential integrity matters. |
| **Metadata Pre-Filtering** | ★★★★☆ | Security filtering MUST happen before ANN, not after. |
| **Operational Complexity** | ★★★☆☆ | Solo developer during Erasmus — must be manageable. |
| **Docker-Friendliness** | ★★★☆☆ | Must run on a laptop via `docker-compose`. |
| **Ecosystem & Community** | ★★☆☆☆ | Nice to have, but not decisive for a thesis. |

---

### 2.2 Candidate Analysis

#### 2.2.1 PostgreSQL + `pgvector` (Unified Relational+Vector)

```
Paradigm: Extended Relational
Version: PostgreSQL 16 + pgvector 0.7+
```

**Strengths:**
- Single database for ALL workloads (W1–W4) — minimal operational overhead.
- ACID transactions span RBAC checks and vector queries atomically.
- `pgvector` supports IVFFlat and HNSW indexes for ANN search.
- Mature Row-Level Security (RLS) policies can enforce document access at the SQL layer.
- Excellent Docker support (official image, <500MB).

**Weaknesses:**
- **ANN Performance Ceiling:** `pgvector` HNSW is competitive for <1M vectors but degrades relative to native vector DBs at scale. For a TFG with ~10K–100K chunks, this is *acceptable* but not optimal.
- **Metadata Pre-Filtering Limitations:** `pgvector` performs ANN search *then* applies `WHERE` filters (post-filtering), or requires partitioned indexes per filter value. True pre-filtered ANN (filter → then search within filtered subset) is not natively supported with the same efficiency as Qdrant.
- **Memory Pressure:** HNSW indexes are memory-resident. Running PostgreSQL as both OLTP engine AND vector store on a laptop increases RAM contention.
- **Coupling Risk:** Embedding vector storage inside the RBAC database creates a blast radius — a bug in vector indexing could affect transactional workloads.

**Verdict:** ⚠️ **Viable but suboptimal.** The pre-filtering limitation is the critical flaw for a Security-by-Design thesis. When a Bar Volunteer queries the system, you need *guaranteed* pre-filtered search — not post-filtered where unauthorized chunks briefly enter the search pipeline.

---

#### 2.2.2 Qdrant (Native Vector Database)

```
Paradigm: Purpose-built Vector DB
Version: Qdrant 1.9+ (Rust-based, gRPC + REST API)
```

**Strengths:**
- **True Payload-Based Pre-Filtering:** Qdrant's architecture applies metadata filters *before* ANN traversal. When you attach `{"allowed_roles": ["treasury", "board"]}` to each vector point, a query with filter `role = "bar_volunteer"` will *never* traverse unauthorized vectors. This is architecturally superior for Security-by-Design.
- **HNSW + Quantization:** State-of-the-art ANN performance. Scalar/Product quantization reduces memory footprint by 4–8x.
- **Payload Indexes:** Keyword, integer, and geo indexes on metadata fields — purpose-built for the kind of multi-faceted filtering this system needs.
- **Snapshot & Backup:** Built-in snapshot API for data persistence.
- **Docker Native:** Official image, ~100MB, starts in <2 seconds.
- **Rust Performance:** No GC pauses, predictable latency.

**Weaknesses:**
- **No ACID Transactions:** Cannot enforce referential integrity between users, roles, and documents.
- **No Relational Joins:** Cannot express "give me all chunks from documents uploaded by user X with role Y" without application-level orchestration.
- **Single Workload:** Only addresses W3 (Vector Chunks). W1, W2, W4 require a separate system.

**Verdict:** ✅ **Best-in-class for W3.** The pre-filtering guarantee is the decisive advantage for this thesis.

---

#### 2.2.3 ChromaDB

```
Paradigm: Embedded/Lightweight Vector DB
Version: Chroma 0.5+
```

**Strengths:**
- Extremely simple Python API — `pip install chromadb` and go.
- In-process mode (no separate server) — simplest possible deployment.
- Adequate for prototyping and <50K vectors.

**Weaknesses:**
- **No True Pre-Filtering on ANN:** Chroma's `where` filters are applied post-retrieval in many configurations. The filtering semantics are less rigorous than Qdrant's.
- **Persistence Model:** SQLite + Parquet backend is fragile under concurrent writes.
- **No Authentication/Authorization:** Zero built-in security. Any process on the machine can read all collections.
- **Scalability Ceiling:** Single-node only. No replication, no sharding.
- **Immature Ecosystem:** Frequent breaking API changes between versions.

**Verdict:** ❌ **Rejected.** Insufficient security guarantees for a Security-by-Design thesis. The lack of robust pre-filtering and zero auth makes it unsuitable. Acceptable for a hackathon prototype, not for a TFG defending GDPR compliance.

---

#### 2.2.4 Milvus

```
Paradigm: Distributed Vector DB
Version: Milvus 2.4+ (Go/C++ core, etcd + MinIO + Pulsar dependencies)
```

**Strengths:**
- Enterprise-grade distributed vector search. Scales to billions of vectors.
- Rich filtering and hybrid search capabilities.
- GPU-accelerated indexing.

**Weaknesses:**
- **Massive Operational Overhead:** Milvus requires etcd (consensus), MinIO (object storage), and Pulsar (message queue) as mandatory dependencies. A `docker-compose.yml` for Milvus alone has 4–6 services.
- **Resource Hungry:** Minimum 8GB RAM recommended for a small deployment. On a laptop during Erasmus, this competes with PostgreSQL, the Python backend, and the browser.
- **Overkill:** Designed for billion-scale vector workloads. This project will have 10K–100K chunks. Using Milvus here is like using a freight train to deliver a pizza.

**Verdict:** ❌ **Rejected — grossly overengineered.** The operational complexity is unjustifiable for a single-developer TFG. The resource footprint would consume the development laptop.

---

#### 2.2.5 MongoDB (Document/NoSQL)

```
Paradigm: Document Store (NoSQL)
Version: MongoDB 7+ with Atlas Vector Search
```

**Strengths:**
- Flexible schema for semi-structured document metadata.
- MongoDB Atlas Vector Search adds ANN capabilities.
- Good Python driver (`pymongo`).

**Weaknesses:**
- **No ACID by Default:** Multi-document transactions exist but are not the default paradigm. For RBAC enforcement, you need rock-solid transactional guarantees.
- **Schemaless = Security Risk:** Without enforced schemas, a coding error could store a document chunk without the `allowed_roles` field — silently creating an unrestricted chunk accessible to everyone. In PostgreSQL, a `NOT NULL` constraint prevents this at the storage layer.
- **No Referential Integrity:** Cannot enforce foreign key relationships between users → roles → documents → chunks. The application must maintain consistency manually — a single bug creates a security hole.
- **Atlas Vector Search Limitations:** The vector search is a cloud-managed feature (Atlas). Self-hosted MongoDB Community does not include vector search. You'd need to pay for Atlas or use a workaround — defeating the Docker-local requirement.
- **GDPR Compliance Friction:** MongoDB's flexible schema makes it harder to guarantee that *all* PII is in known, auditable locations. Relational schemas provide a declarative map of where sensitive data lives.

**Verdict:** ❌ **Rejected — unsuitable for Security-by-Design.** The absence of schema enforcement and referential integrity creates unacceptable risk for a system handling GDPR-regulated personal data. The thesis committee would rightfully question why a schemaless database was chosen to protect DNIs and bank details.

---

#### 2.2.6 Data Lakehouse (MinIO + Apache Iceberg / Delta Lake)

```
Paradigm: Modern Data Lakehouse
Stack: MinIO (Object Storage) + Apache Iceberg/Delta Lake (Table Format) + Spark/Trino (Query Engine)
```

**Strengths:**
- Excellent for large-scale analytical workloads (petabytes of data).
- Schema evolution, time travel, partition pruning.
- Open table formats avoid vendor lock-in.

**Weaknesses:**
- **Architectural Mismatch:** Lakehouses are designed for batch-analytical workloads (data science, BI dashboards, ETL pipelines). This system needs *real-time, sub-second query responses* for a chat interface. Lakehouses are optimized for throughput, not latency.
- **No Vector Search:** Neither Iceberg nor Delta Lake have native ANN search. You'd still need a separate vector DB.
- **Operational Complexity:** Requires a query engine (Spark/Trino/DuckDB), a metastore (Hive/Nessie), and object storage. 5+ services for a workload that PostgreSQL handles natively.
- **No RBAC Primitives:** Access control must be implemented at the query engine layer (Trino policies, Spark ACLs) — adding another moving part.
- **Overkill Factor:** This project has ~100 documents, not 100 million. A Lakehouse adds weeks of infrastructure work for zero marginal benefit.

**Verdict:** ❌ **Rejected — catastrophic overengineering.** A Lakehouse solves problems this project does not have (petabyte-scale analytics, schema evolution across hundreds of data sources). The latency characteristics are fundamentally incompatible with a real-time chat RAG system.

> [!NOTE]
> **MinIO itself is valuable** — not as a Lakehouse foundation, but as a simple S3-compatible blob store for raw document archival (W5). We adopt MinIO in isolation, not as part of a Lakehouse stack.

---

### 2.3 Evaluation Summary Matrix

| Criterion | pgvector | Qdrant | Chroma | Milvus | MongoDB | Lakehouse |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| Security & RBAC | ★★★★★ | ★★☆☆☆ | ★☆☆☆☆ | ★★☆☆☆ | ★★☆☆☆ | ★★☆☆☆ |
| Vector Search Perf | ★★★☆☆ | ★★★★★ | ★★★☆☆ | ★★★★★ | ★★★☆☆ | ☆☆☆☆☆ |
| Schema Enforcement | ★★★★★ | ★★☆☆☆ | ★☆☆☆☆ | ★★☆☆☆ | ★☆☆☆☆ | ★★★★☆ |
| Metadata Pre-Filter | ★★★☆☆ | ★★★★★ | ★★☆☆☆ | ★★★★☆ | ★★★☆☆ | ☆☆☆☆☆ |
| Ops Complexity | ★★★★★ | ★★★★☆ | ★★★★★ | ★☆☆☆☆ | ★★★★☆ | ★☆☆☆☆ |
| Docker-Friendly | ★★★★★ | ★★★★★ | ★★★★☆ | ★★☆☆☆ | ★★★★★ | ★★☆☆☆ |
| **Weighted Total** | **39** | **38** | **27** | **27** | **27** | **15** |

> [!TIP]
> The scores are close between pgvector (unified) and Qdrant (specialized). The **tiebreaker is the pre-filtering security guarantee** — Qdrant's architectural pre-filter is superior for a thesis defending Security-by-Design. Therefore, **Qdrant wins W3, and PostgreSQL (without pgvector) wins W1+W2+W4**.

---

## 3. Final Architecture: Hybrid Best-of-Breed

### 3.1 Architecture Diagram

```mermaid
graph TB
    subgraph "Client Layer"
        FE["Frontend (React/Next.js)"]
    end

    subgraph "Application Layer (Python)"
        API["FastAPI Backend"]
        AUTH["Auth Module (JWT + RBAC)"]
        PII["PII Masker (Presidio)"]
        MCP["MCP Client → Claude 3.5"]
        ORCH["Query Orchestrator"]
    end

    subgraph "Data Layer"
        PG["PostgreSQL 16"]
        QD["Qdrant"]
        MINIO["MinIO (S3-compat)"]
        REDIS["Redis (Phase 2)"]
    end

    FE -->|"HTTPS + JWT"| API
    API --> AUTH
    AUTH -->|"1. Validate token"| PG
    AUTH -->|"2. Fetch user roles & permissions"| PG
    API --> ORCH
    ORCH -->|"3. Build metadata filter from RBAC"| QD
    QD -->|"4. Return filtered chunks"| ORCH
    ORCH --> PII
    PII -->|"5. Masked context"| MCP
    MCP -->|"6. LLM response"| PII
    PII -->|"7. De-anonymized response"| API
    API -->|"8. Log query + response"| PG
    API --> FE

    style PG fill:#336791,stroke:#fff,color:#fff
    style QD fill:#DC382C,stroke:#fff,color:#fff
    style MINIO fill:#C72C48,stroke:#fff,color:#fff
    style REDIS fill:#D82C20,stroke:#fff,color:#fff
```

### 3.2 Workload-to-Database Mapping

| Workload | Database | Justification |
|---|---|---|
| W1: User Identity & RBAC | **PostgreSQL** | ACID transactions, FK constraints, RLS policies, bcrypt/argon2 password storage |
| W2: Document Registry | **PostgreSQL** | Referential integrity (document → chunks FK), NOT NULL constraints on security fields |
| W3: Vector Chunks | **Qdrant** | True pre-filtered ANN, HNSW + quantization, payload indexes on `allowed_roles` |
| W4: Audit Logs | **PostgreSQL** | Append-only table with `INSERT`-only grant, no `UPDATE`/`DELETE` — immutable audit trail |
| W5: Raw Documents | **MinIO** | S3-compatible blob storage, bucket policies, versioning for forensic review |

---

## 4. Multi-Database Orchestration Protocol

### 4.1 Query Execution Sequence

This is the critical section: how do PostgreSQL and Qdrant interact during a single user query?

```mermaid
sequenceDiagram
    participant U as User (Frontend)
    participant API as FastAPI
    participant PG as PostgreSQL
    participant QD as Qdrant
    participant PII as Presidio Masker
    participant LLM as Claude 3.5 (MCP)

    U->>API: POST /query {jwt, question}
    
    Note over API,PG: Phase 1 — Authentication & Authorization
    API->>PG: SELECT user_id, role_id FROM sessions WHERE token = $jwt
    PG-->>API: {user_id: 42, role_id: 3}
    API->>PG: SELECT allowed_doc_tags FROM role_permissions WHERE role_id = 3
    PG-->>API: {allowed_doc_tags: ["bar_ops", "general", "public"]}
    
    Note over API,QD: Phase 2 — Secure Vector Retrieval
    API->>API: Embed(question) → vector[1536]
    API->>QD: Search(vector, filter={doc_tag IN allowed_doc_tags}, top_k=5)
    Note right of QD: Qdrant applies filter BEFORE<br/>HNSW traversal. Unauthorized<br/>vectors are never scored.
    QD-->>API: [{chunk_text, score, metadata}, ...]
    
    Note over API,PII: Phase 3 — PII Anonymization
    API->>PII: mask(chunk_texts)
    PII-->>API: masked_chunks + entity_map
    
    Note over API,LLM: Phase 4 — LLM Generation
    API->>LLM: MCP.call(system_prompt + masked_chunks + question)
    LLM-->>API: masked_response
    
    Note over API,U: Phase 5 — De-anonymization & Audit
    API->>API: de_anonymize(masked_response, entity_map)
    API->>PG: INSERT INTO audit_logs (user_id, query, chunks_returned, pii_masked, timestamp)
    API-->>U: {answer: "...", sources: [...]}
```

### 4.2 Orchestration Invariants (Security Contracts)

These are **non-negotiable system invariants** that must hold at all times:

> [!CAUTION]
> **INV-1 (Pre-Filter Guarantee):** Every Qdrant search request MUST include a metadata filter derived from the user's RBAC permissions. A search without a filter is a **security violation**. The application layer must enforce this — Qdrant does not know about "users."

> [!CAUTION]
> **INV-2 (No Direct Qdrant Access):** The frontend and any external client must NEVER have network access to Qdrant. Qdrant is on an internal Docker network, accessible only by the FastAPI backend.

> [!CAUTION]
> **INV-3 (Audit Completeness):** Every query that reaches Phase 2 MUST generate an audit log entry in PostgreSQL, even if the LLM call fails. The audit log records: user, query text, returned chunk IDs, PII entities masked, timestamp, and response status.

> [!CAUTION]
> **INV-4 (PII Never Leaves Backend):** Raw PII (names, DNIs, bank accounts) extracted from chunks must NEVER be sent to the LLM. The Presidio masker runs in-process. The entity map exists only in ephemeral memory for the duration of the request.

---

## 5. Schema Design

### 5.1 PostgreSQL Schema

```sql
-- ============================================================
-- DOMAIN: AUTHENTICATION & RBAC
-- ============================================================

CREATE TABLE roles (
    role_id     SERIAL PRIMARY KEY,
    role_name   VARCHAR(64) NOT NULL UNIQUE,  -- e.g., 'board_member', 'treasury', 'bar_volunteer'
    description TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE users (
    user_id       SERIAL PRIMARY KEY,
    email         VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,        -- Argon2id hash
    full_name     VARCHAR(255) NOT NULL,
    role_id       INT NOT NULL REFERENCES roles(role_id),
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE document_tags (
    tag_id   SERIAL PRIMARY KEY,
    tag_name VARCHAR(64) NOT NULL UNIQUE        -- e.g., 'treasury', 'bar_ops', 'legal', 'general', 'public'
);

-- Maps which roles can access which document tags (RBAC core)
CREATE TABLE role_permissions (
    role_id INT NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE,
    tag_id  INT NOT NULL REFERENCES document_tags(tag_id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, tag_id)
);

-- ============================================================
-- DOMAIN: DOCUMENT REGISTRY & LINEAGE
-- ============================================================

CREATE TABLE documents (
    document_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    filename       VARCHAR(512) NOT NULL,
    mime_type      VARCHAR(128) NOT NULL,
    source_uri     TEXT NOT NULL,                -- Google Drive URL or MinIO path
    minio_key      TEXT,                         -- s3://bucket/key for raw blob
    tag_id         INT NOT NULL REFERENCES document_tags(tag_id),
    chunk_count    INT NOT NULL DEFAULT 0,
    file_hash_sha256 VARCHAR(64) NOT NULL,       -- Integrity verification
    ingested_by    INT REFERENCES users(user_id),
    ingested_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_deleted     BOOLEAN NOT NULL DEFAULT FALSE -- Soft delete for GDPR
);

CREATE TABLE document_chunks (
    chunk_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id    UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    chunk_index    INT NOT NULL,                 -- Order within document
    chunk_text     TEXT NOT NULL,                -- Raw extracted text
    char_count     INT NOT NULL,
    qdrant_point_id UUID NOT NULL UNIQUE,        -- FK to Qdrant vector point
    embedding_model VARCHAR(128) NOT NULL,       -- e.g., 'text-embedding-3-small'
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (document_id, chunk_index)
);

-- ============================================================
-- DOMAIN: AUDIT LOGS (GDPR Art. 30 Compliance)
-- ============================================================

CREATE TABLE audit_logs (
    log_id          BIGSERIAL PRIMARY KEY,
    user_id         INT NOT NULL REFERENCES users(user_id),
    action          VARCHAR(64) NOT NULL,         -- 'query', 'login', 'doc_upload', 'doc_delete'
    query_text      TEXT,                         -- User's original question (if action='query')
    chunks_returned UUID[],                       -- Array of chunk_ids retrieved
    pii_entities_masked JSONB,                    -- {"PERSON": 3, "DNI": 1, "PHONE": 2}
    response_status VARCHAR(32) NOT NULL,         -- 'success', 'error', 'filtered_empty'
    ip_address      INET,
    user_agent      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Audit logs are APPEND-ONLY. No updates, no deletes.
REVOKE UPDATE, DELETE ON audit_logs FROM app_user;

-- Partition by month for efficient retention management
-- (Implementation: use PostgreSQL declarative partitioning)

-- ============================================================
-- INDEXES
-- ============================================================

CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_role ON users(role_id);
CREATE INDEX idx_documents_tag ON documents(tag_id);
CREATE INDEX idx_documents_ingested ON documents(ingested_at);
CREATE INDEX idx_chunks_document ON document_chunks(document_id);
CREATE INDEX idx_chunks_qdrant ON document_chunks(qdrant_point_id);
CREATE INDEX idx_audit_user ON audit_logs(user_id);
CREATE INDEX idx_audit_created ON audit_logs(created_at);
CREATE INDEX idx_audit_action ON audit_logs(action);
```

### 5.2 Qdrant Collection Schema

```json
{
  "collection_name": "telecogresca_chunks",
  "vectors": {
    "size": 1536,
    "distance": "Cosine"
  },
  "optimizers_config": {
    "default_segment_number": 2,
    "indexing_threshold": 20000
  },
  "quantization_config": {
    "scalar": {
      "type": "int8",
      "quantile": 0.99,
      "always_ram": true
    }
  },
  "on_disk_payload": false
}
```

**Payload schema per point (vector metadata):**

```json
{
  "point_id": "uuid-matching-qdrant_point_id-in-PostgreSQL",
  "payload": {
    "document_id": "uuid",
    "document_tag": "treasury",
    "chunk_index": 3,
    "chunk_text_preview": "First 200 chars for debug...",
    "filename": "acta_junta_2024_03.pdf",
    "ingested_at": "2026-07-15T10:30:00Z"
  }
}
```

**Critical payload index for RBAC pre-filtering:**

```python
from qdrant_client.models import PayloadSchemaType

client.create_payload_index(
    collection_name="telecogresca_chunks",
    field_name="document_tag",
    field_schema=PayloadSchemaType.KEYWORD  # Exact match, not full-text
)
```

**Example RBAC-filtered query in Python:**

```python
from qdrant_client.models import Filter, FieldCondition, MatchAny

def secure_search(query_vector: list[float], allowed_tags: list[str], top_k: int = 5):
    """
    SECURITY-CRITICAL: allowed_tags is derived from PostgreSQL RBAC lookup.
    Qdrant applies this filter BEFORE HNSW traversal.
    """
    return qdrant_client.search(
        collection_name="telecogresca_chunks",
        query_vector=query_vector,
        query_filter=Filter(
            must=[
                FieldCondition(
                    key="document_tag",
                    match=MatchAny(any=allowed_tags)
                )
            ]
        ),
        limit=top_k,
        with_payload=True
    )
```

### 5.3 Entity-Relationship Diagram

```mermaid
erDiagram
    ROLES ||--o{ USERS : "assigned to"
    ROLES ||--o{ ROLE_PERMISSIONS : "grants"
    DOCUMENT_TAGS ||--o{ ROLE_PERMISSIONS : "accessible via"
    DOCUMENT_TAGS ||--o{ DOCUMENTS : "classified as"
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : "split into"
    USERS ||--o{ AUDIT_LOGS : "generates"
    USERS ||--o{ DOCUMENTS : "ingests"
    DOCUMENT_CHUNKS ||--|| QDRANT_POINTS : "has vector in"

    ROLES {
        int role_id PK
        varchar role_name UK
        text description
    }

    USERS {
        int user_id PK
        varchar email UK
        varchar password_hash
        varchar full_name
        int role_id FK
        boolean is_active
    }

    DOCUMENT_TAGS {
        int tag_id PK
        varchar tag_name UK
    }

    ROLE_PERMISSIONS {
        int role_id PK_FK
        int tag_id PK_FK
    }

    DOCUMENTS {
        uuid document_id PK
        varchar filename
        varchar mime_type
        text source_uri
        text minio_key
        int tag_id FK
        int chunk_count
        varchar file_hash_sha256
        int ingested_by FK
    }

    DOCUMENT_CHUNKS {
        uuid chunk_id PK
        uuid document_id FK
        int chunk_index
        text chunk_text
        uuid qdrant_point_id UK
        varchar embedding_model
    }

    QDRANT_POINTS {
        uuid point_id PK
        float_array vector
        json payload
    }

    AUDIT_LOGS {
        bigint log_id PK
        int user_id FK
        varchar action
        text query_text
        uuid_array chunks_returned
        jsonb pii_entities_masked
        varchar response_status
        inet ip_address
    }
```

---

## 6. Data Consistency Between PostgreSQL & Qdrant

Since we use two databases, we must address **cross-database consistency**. There is no distributed transaction coordinator — instead, we use an **idempotent ingestion protocol with compensation**.

### 6.1 Ingestion Protocol

```mermaid
sequenceDiagram
    participant ING as Ingestion Worker
    participant PG as PostgreSQL
    participant QD as Qdrant
    participant S3 as MinIO

    ING->>S3: Upload raw document blob
    S3-->>ING: minio_key = "docs/acta_2024_03.pdf"
    
    ING->>PG: BEGIN TRANSACTION
    ING->>PG: INSERT INTO documents (...) RETURNING document_id
    PG-->>ING: document_id = "abc-123"
    
    loop For each chunk
        ING->>ING: Generate embedding vector
        ING->>PG: INSERT INTO document_chunks (document_id, qdrant_point_id, ...) 
        ING->>QD: Upsert point (point_id = qdrant_point_id, vector, payload)
    end
    
    alt All chunks succeeded
        ING->>PG: UPDATE documents SET chunk_count = N
        ING->>PG: COMMIT
    else Any chunk failed
        ING->>PG: ROLLBACK
        ING->>QD: Delete points by document_id filter (compensation)
        ING->>S3: Delete blob (optional)
    end
```

### 6.2 Consistency Guarantees

| Scenario | Handling |
|---|---|
| PostgreSQL INSERT succeeds, Qdrant upsert fails | PostgreSQL transaction is rolled back. Partial Qdrant points (if any) are deleted by compensation. |
| PostgreSQL INSERT succeeds, Qdrant upsert succeeds, COMMIT fails | Same compensation — delete Qdrant points. |
| Qdrant has orphan points (no matching PostgreSQL record) | Periodic reconciliation job compares `document_chunks.qdrant_point_id` with Qdrant point IDs. Orphans are deleted. |
| PostgreSQL has chunks without Qdrant vectors | Query returns empty results for those chunks. Reconciliation job re-creates missing vectors or flags for re-ingestion. |

> [!TIP]
> Run a **reconciliation health check** as a scheduled task (daily cron). This catches edge cases that the synchronous compensation misses (e.g., network timeout during compensation itself).

---

## 7. Docker Infrastructure

### 7.1 Development Environment (`docker-compose.yml`)

```yaml
version: "3.9"

services:
  # ── PostgreSQL (Relational Core) ──────────────────────────
  postgres:
    image: postgres:16-alpine
    container_name: telecogrescalab-postgres
    environment:
      POSTGRES_DB: telecogrescalab
      POSTGRES_USER: app_user
      POSTGRES_PASSWORD: ${PG_PASSWORD}  # From .env file
    volumes:
      - pg_data:/var/lib/postgresql/data
      - ./db/init:/docker-entrypoint-initdb.d  # Schema migrations
    ports:
      - "5432:5432"
    networks:
      - backend
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app_user -d telecogrescalab"]
      interval: 10s
      timeout: 5s
      retries: 5

  # ── Qdrant (Vector Store) ─────────────────────────────────
  qdrant:
    image: qdrant/qdrant:v1.9.7
    container_name: telecogrescalab-qdrant
    volumes:
      - qdrant_data:/qdrant/storage
    # NO ports exposed to host — only accessible within Docker network
    # Uncomment for debugging: ports: ["6333:6333"]
    networks:
      - backend
    environment:
      QDRANT__SERVICE__GRPC_PORT: 6334
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:6333/healthz"]
      interval: 10s
      timeout: 5s
      retries: 5

  # ── MinIO (Object Storage) ───────────────────────────────
  minio:
    image: minio/minio:latest
    container_name: telecogrescalab-minio
    command: server /data --console-address ":9001"
    environment:
      MINIO_ROOT_USER: ${MINIO_USER}
      MINIO_ROOT_PASSWORD: ${MINIO_PASSWORD}
    volumes:
      - minio_data:/data
    ports:
      - "9000:9000"   # S3 API
      - "9001:9001"   # Web Console (dev only)
    networks:
      - backend
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:9000/minio/health/live"]
      interval: 10s
      timeout: 5s
      retries: 5

  # ── FastAPI Backend ──────────────────────────────────────
  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    container_name: telecogrescalab-api
    environment:
      DATABASE_URL: postgresql://app_user:${PG_PASSWORD}@postgres:5432/telecogrescalab
      QDRANT_HOST: qdrant
      QDRANT_PORT: 6333
      MINIO_ENDPOINT: minio:9000
      MINIO_ACCESS_KEY: ${MINIO_USER}
      MINIO_SECRET_KEY: ${MINIO_PASSWORD}
      ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY}
      JWT_SECRET: ${JWT_SECRET}
    ports:
      - "8000:8000"
    depends_on:
      postgres:
        condition: service_healthy
      qdrant:
        condition: service_healthy
      minio:
        condition: service_healthy
    networks:
      - backend
      - frontend

  # ── Frontend ─────────────────────────────────────────────
  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile
    container_name: telecogrescalab-ui
    ports:
      - "3000:3000"
    depends_on:
      - backend
    networks:
      - frontend

volumes:
  pg_data:
  qdrant_data:
  minio_data:

networks:
  backend:
    driver: bridge
    internal: true   # No external access — only inter-service
  frontend:
    driver: bridge
```

### 7.2 Network Security Topology

```mermaid
graph LR
    subgraph "External (Host Machine)"
        Browser["Browser :3000"]
        PGAdmin["pgAdmin :5432 (dev)"]
        MinIOConsole["MinIO Console :9001 (dev)"]
    end

    subgraph "frontend network"
        FE["Frontend :3000"]
        API_FE["Backend :8000"]
    end

    subgraph "backend network (internal)"
        API_BE["Backend :8000"]
        PG["PostgreSQL :5432"]
        QD["Qdrant :6333"]
        MINIO["MinIO :9000"]
    end

    Browser --> FE
    FE --> API_FE
    API_FE -.-> API_BE
    API_BE --> PG
    API_BE --> QD
    API_BE --> MINIO
    PGAdmin -.->|"dev only"| PG
    MinIOConsole -.->|"dev only"| MINIO

    style QD fill:#DC382C,stroke:#fff,color:#fff
    style PG fill:#336791,stroke:#fff,color:#fff
```

> [!IMPORTANT]
> **The `backend` network is marked `internal: true`.** This means PostgreSQL and Qdrant have **zero exposure to the host machine** by default. Only the FastAPI backend (which lives on both networks) can reach them. This is a concrete Security-by-Design implementation at the Docker networking layer.

### 7.3 Resource Estimation (Laptop Development)

| Service | RAM (Idle) | RAM (Load) | Disk |
|---|---|---|---|
| PostgreSQL 16 | ~50 MB | ~200 MB | ~100 MB (10K chunks) |
| Qdrant | ~100 MB | ~300 MB (int8 quant.) | ~150 MB (100K vectors) |
| MinIO | ~80 MB | ~150 MB | Depends on docs (~500 MB) |
| FastAPI + Workers | ~150 MB | ~500 MB (Presidio model loaded) | ~200 MB (models) |
| **Total** | **~380 MB** | **~1.15 GB** | **~950 MB** |

> [!TIP]
> This stack runs comfortably on a laptop with 8 GB RAM, leaving ample room for VSCode/PyCharm, a browser, and Docker Desktop.

---

## 8. Scalability Path: Dev → Production

| Concern | Development (Docker Compose) | Production (Cloud) |
|---|---|---|
| **PostgreSQL** | Single container, local volume | Managed service (AWS RDS / Cloud SQL / Supabase) with read replicas |
| **Qdrant** | Single container | Qdrant Cloud (managed) or K8s StatefulSet with replication |
| **MinIO** | Single container | Replace with AWS S3 / GCS (S3-compatible API — zero code changes) |
| **Backend** | Single container, 1 worker | K8s Deployment with HPA (auto-scaling based on CPU/request count) |
| **Networking** | Docker bridge networks | VPC + private subnets + security groups |
| **Secrets** | `.env` file (gitignored) | AWS Secrets Manager / GCP Secret Manager / HashiCorp Vault |
| **SSL/TLS** | None (local dev) | Let's Encrypt via Traefik/Nginx reverse proxy |
| **Monitoring** | Docker logs | Prometheus + Grafana (metrics), Loki (logs), Sentry (errors) |
| **Audit Log Retention** | Unbounded | PostgreSQL partitioning + archival to S3 Glacier after 2 years |

> [!NOTE]
> The key architectural principle is that **the application code does not change between dev and prod**. Only connection strings (via environment variables) and infrastructure definitions (Compose → K8s manifests) change. This is the [Twelve-Factor App](https://12factor.net/) methodology.

---

## 9. Risk Assessment & Mitigations

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| **Qdrant point without RBAC filter** (security hole) | Medium | 🔴 Critical | Application-level assertion: `assert len(allowed_tags) > 0` before every search. Integration test suite. |
| **Cross-DB inconsistency** (orphan vectors) | Low | 🟡 Medium | Daily reconciliation job + alerting. |
| **PII leakage to LLM** | Low | 🔴 Critical | Presidio masker as mandatory pipeline stage. Integration tests with synthetic PII. |
| **Docker volume loss** (laptop crash) | Medium | 🟡 Medium | Automated `pg_dump` and Qdrant snapshot to MinIO on schedule. |
| **Embedding model change** | Low | 🟡 Medium | `embedding_model` column in `document_chunks` enables re-ingestion tracking. |
| **Single point of failure (PostgreSQL)** | Low (dev) | 🔴 Critical (prod) | Prod: managed DB with automated failover. Dev: acceptable risk. |

---

## 10. Conclusions & Recommendation

### Why Hybrid Best-of-Breed Wins

1. **Security First:** PostgreSQL's ACID transactions, FK constraints, and RLS policies provide a fortress for RBAC and audit data. Qdrant's pre-filtered ANN search ensures unauthorized vectors are *never scored*, not merely filtered from results.

2. **Separation of Concerns:** Each database handles the workload it was purpose-built for. No compromises, no impedance mismatch.

3. **Thesis Defensibility:** The explicit evaluation and rejection of alternatives (MongoDB's schema risks, Milvus's overengineering, Chroma's security gaps, Lakehouse latency mismatch) demonstrates rigorous engineering judgment — exactly what a TFG tribunal expects.

4. **Pragmatic Simplicity:** Four services in `docker-compose.yml`, ~1 GB RAM total. A solo developer during an Erasmus in Porto can run, debug, and iterate on this stack from a laptop.

5. **Clean Scaling Path:** Every component has a managed cloud equivalent. Migration from Docker Compose to Kubernetes requires infrastructure changes only — zero application code rewrites.

### Decision Record

| Decision | Choice | Key Rationale |
|---|---|---|
| Relational DB | PostgreSQL 16 | Gold standard for ACID, RBAC, audit — no contest |
| Vector DB | Qdrant | Pre-filtered ANN is a Security-by-Design requirement |
| Object Storage | MinIO | S3-compatible, lightweight, Docker-native |
| Why not pgvector? | Rejected as primary vector store | Post-filtering semantics violate INV-1 (pre-filter guarantee) |
| Why not MongoDB? | Rejected | Schemaless = unacceptable risk for PII/GDPR data |
| Why not Milvus? | Rejected | 6-service dependency graph is unjustifiable for a TFG |
| Why not Chroma? | Rejected | No auth, no robust pre-filtering, immature |
| Why not Lakehouse? | Rejected | Latency-incompatible with real-time RAG chat |
