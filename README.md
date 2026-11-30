# TelecogRescaLab Secure RAG

Bachelor's thesis (TFG) project — FIB, UPC Barcelona. A **security-by-design RAG assistant** for Telecogresca association documents (meeting minutes and mailing lists), with RBAC-aware retrieval.

This repository covers infrastructure, schema, the MCP authorization boundary, Google Drive ingestion (discovery → extraction → chunking → embedding → MinIO / PostgreSQL / Qdrant), RBAC-filtered retrieval over MCP, and a stage web UI (`backend/stage`) for association members to try the corpus with Google login.

## Architecture

Hybrid stack with a clear split of workloads, reached exclusively through an MCP server:

| Layer | Technology | Role |
| :--- | :--- | :--- |
| Protocol boundary | **MCP server** (`mcp` SDK v2) | Publishes RAG capabilities as tools/resources; authorizes every call |
| Relational core | PostgreSQL 16 | Users, RBAC, document registry, email metadata, audit logs |
| Vector store | Qdrant | Hybrid dense + BM25 retrieval, payload pre-filtered for RBAC |
| Object storage | MinIO | Raw PDF / DOCX / EML blobs (never exposed over MCP) |
| Backend | Python 3.11+ | MCP server + ingestion worker (Phase 2) + FastAPI web API (Phase 4) |

The LLM host (Claude, or any MCP-capable agent) is the **client**; this system is the **server**. Two independent checks gate every call: OAuth scopes decide which tool may run, and PostgreSQL `role_permissions` decide which documents the caller may read. Token claims are never trusted for document access, and a caller with no tag grants is denied before Qdrant is contacted.

**Ingestion:** Google Drive (minutes) is implemented — discovery, extraction with per-block source locators, block-aware chunking, embeddings, and idempotent loading into PostgreSQL + Qdrant + MinIO. Gmail API / IMAP (emails) is still planned.

See [`docs/mcp_architecture.md`](docs/mcp_architecture.md) for the authorization design, [`docs/rag_architecture.md`](docs/rag_architecture.md) for the two-stage hybrid retriever, and `database_architecture.md` / `implementation_plan.md` for the storage rationale and roadmap.

## Project layout

```
.
├── backend/                 # Python application root (Docker build context)
│   ├── mcp_server/          # MCP boundary: the only path from a model to data
│   │   ├── server.py        # MCPServer bootstrap (auth, lifespan, registration)
│   │   ├── config.py        # MCP_* settings
│   │   ├── guard.py         # authorize_tool_call: the single enforcement path
│   │   ├── audit.py         # audit_logs records for tool calls
│   │   ├── auth/            # Token introspection + subject → Principal
│   │   ├── rbac/            # Scope registry and policy decisions
│   │   ├── tools/           # retrieval.py, operations.py
│   │   └── resources/       # catalog.py (RBAC model, accessible tags)
│   ├── app/                 # FastAPI web API (Phase 4)
│   ├── config/              # Data-layer settings
│   ├── db/                  # PostgreSQL / Qdrant / MinIO clients (Phase 2)
│   ├── ingestion/
│   │   ├── gdrive/          # Drive auth, folder walk, export/download
│   │   ├── extraction/      # PDF/DOC/DOCX/ODT/XLSX/TXT/HTML → located blocks
│   │   ├── records.py       # Traceability record mapped to the DB schema
│   │   ├── gmail/           # Gmail / IMAP connector
│   │   ├── cleaners/        # Regex / rule-based cleaning
│   │   ├── chunking/        # Block-aware, token-budgeted splitting
│   │   ├── retrieval/       # Hybrid search (dense + BM25) and local rerank
│   │   ├── embedding/       # OpenAI embeddings (+ offline deterministic)
│   │   ├── loading/         # MinIO / PostgreSQL / Qdrant sinks and ordering
│   │   └── worker.py        # Worker entrypoint (placeholder)
│   ├── scripts/             # test_gdrive_ingestion.py, load_ingested_data.py
│   ├── tests/               # RBAC + extraction + loading tests
│   ├── Dockerfile
│   ├── requirements.txt
│   └── pyproject.toml
├── db/init/                 # PostgreSQL bootstrap SQL (mounted into Compose)
├── docs/                    # MCP boundary, Drive setup, loading the stack
├── secrets/                 # Credential files (gitignored; `.gitkeep` only)
├── docker-compose.yml       # postgres, qdrant, minio, mcp-server
├── .env.example
└── database_architecture.md, implementation_plan.md
```

The Python packages live under `backend/` (not a top-level `src/`) so they match `docker-compose` (`build.context: ./backend`) and `CMD ["python", "-m", "ingestion.worker"]`.

## Local setup

1. Copy environment template:

   ```bash
   cp .env.example .env
   ```

   Fill in passwords and API keys. Place Google service-account JSON under `secrets/` (never commit it).

2. Start data services:

   ```bash
   docker compose up -d
   ```

3. Python environment for backend development:

   ```bash
   python -m venv .venv
   .venv\Scripts\activate          # Windows
   pip install -r backend/requirements.txt
   ```

4. Run the tests:

   ```bash
   cd backend && pytest
   ```

## First ingestion test (Google Drive)

Set up an OAuth client and run a live read of a Drive folder, writing text plus
full provenance to `data/ingestion_test/` without touching the databases:

```powershell
.\.venv\Scripts\python.exe backend\scripts\test_gdrive_ingestion.py --list-only
.\.venv\Scripts\python.exe backend\scripts\test_gdrive_ingestion.py
```

Step-by-step credential setup is in
[`docs/gdrive_ingestion_setup.md`](docs/gdrive_ingestion_setup.md). A personal
"My Drive" requires the OAuth flow: a service account has its own empty Drive
and cannot see those files.

## Loading the artifacts into the stack

A second script persists that directory into the three stores — raw bytes to
MinIO, registry rows and chunk text to PostgreSQL, one vector per chunk to
Qdrant:

```powershell
.\.venv\Scripts\python.exe backend\scripts\load_ingested_data.py --dry-run
.\.venv\Scripts\python.exe backend\scripts\load_ingested_data.py
```

Re-running it is safe and is the supported way to repair a load that failed
halfway: content-addressed object keys, an upsert on `(source_type,
external_id)`, and deterministic point ids mean a second run writes nothing new.
It needs `db/init/004_loader_schema.sql` applied. See
[`docs/loading_into_the_stack.md`](docs/loading_into_the_stack.md).

The MCP server is an OAuth 2.1 resource server (`MCP_OAUTH_*`). Until Keycloak is
running, local questions go through `backend/scripts/ask.py`, which starts the
MCP process with `MCP_ALLOW_LOCAL_ROLE_TOKENS` and sends `Bearer role:<section>`
(`role:junta`, `role:catering`, …). Document grants still come from PostgreSQL;
`test_search.py` is an operator check and does not apply RBAC.

```powershell
.\.venv\Scripts\python.exe backend\scripts\ask.py --list-roles
.\.venv\Scripts\python.exe backend\scripts\ask.py --role catering
.\.venv\Scripts\python.exe backend\scripts\ask.py --role junta "Què es va acordar a totgresca?"
```

## Security invariants (design)

- Every Qdrant search must include an RBAC-derived metadata filter (pre-filter, not post-filter); an empty filter denies the call.
- Qdrant is internal to the backend network in production; clients never query it directly.
- The MCP server is an OAuth 2.1 resource server: tokens are verified and audience-bound on every request, never issued here.
- Scopes gate tools; PostgreSQL grants gate documents. The two are checked independently.
- Raw PII must not be sent to the LLM (Presidio masking in Phase 4).
- Audit logs in PostgreSQL are append-oriented (GDPR Art. 30) and record denied calls too.
