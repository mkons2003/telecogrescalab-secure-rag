# Secure RAG with RBAC and MCP

[![CI](https://github.com/mkons2003/telecogrescalab-secure-rag/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mkons2003/telecogrescalab-secure-rag/actions/workflows/ci.yml)

Bachelor's thesis at FIB, Universitat Politècnica de Catalunya. A document assistant for the student association Telecogresca: members can ask questions about internal files, and the system only returns fragments their role is allowed to see.

The model never talks to the databases. Every question goes through an MCP server, which checks the caller's role before any text is read.

![Overview of the retrieval and access-control flow](docs/overview.png)

## What it does

- Ingests Google Drive documents: PDF, DOCX, DOC, ODT and spreadsheets.
- Keeps a source locator on each block, so an answer can cite the file and the section or sheet.
- Redacts Spanish national IDs in extracted text before indexing.
- Stores raw files in MinIO, text and permissions in PostgreSQL, and vectors in Qdrant. The Qdrant payload holds identifiers and a tag, not the document text.
- Retrieves with hybrid search: dense embeddings and BM25, then a local FlashRank rerank.
- Enforces role-based access. A section sees its own folder and the shared minutes. The board can see the corpus. A caller with no grants is denied before Qdrant is queried.
- Serves a trial web UI with Google login, so association members can ask questions against the deployed stack.

Email ingestion is designed and not yet connected. The corpus in use is Google Drive.

## Architecture

| Layer | Technology | Role |
| :--- | :--- | :--- |
| Authorization boundary | MCP server | Publishes retrieval as tools and authorizes every call |
| Relational core | PostgreSQL 16 | Documents, chunk text, roles, grants, audit log |
| Vector search | Qdrant | Dense and BM25 retrieval, pre-filtered by tag |
| Object storage | MinIO | Original files, never exposed through MCP |
| Application | Python, FastAPI | Ingestion, retrieval, and the trial web UI |
| Deployment | Docker Compose | PostgreSQL, Qdrant, MinIO, MCP server, and the web UI |

Two checks run on every call. The token decides which tool may run. PostgreSQL decides which documents that role may read. The token is not trusted for document access.

Further design notes: [MCP boundary](docs/mcp_architecture.md), [hybrid retrieval](docs/rag_architecture.md), [storage](database_architecture.md).

## Run it locally

```bash
cp .env.example .env
docker compose up -d
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
cd backend && pytest
```

Fill `.env` with local passwords and API keys. Do not commit `.env` or anything under `secrets/`.

Google Drive credentials are described in [docs/gdrive_ingestion_setup.md](docs/gdrive_ingestion_setup.md). Loading extracted files into the three stores is described in [docs/loading_into_the_stack.md](docs/loading_into_the_stack.md).

A local question, with a development role token:

```powershell
.\.venv\Scripts\python.exe backend\scripts\ask.py --role junta "Què es va acordar a totgresca?"
```

## Continuous integration

GitHub Actions runs linting, unit tests, and integration tests on every push to `main` and on every pull request that targets it.

- **Lint** runs `ruff check .` (version pinned in `backend/requirements-dev.txt`).
- **Unit tests** need no external services.
- **Integration tests** need PostgreSQL. CI starts a temporary PostgreSQL 16, and the job fails if the database is unreachable. Locally, these tests are skipped when there is no server.

To run locally: `cd backend && ruff check .` and `cd backend && pytest`.

The pipeline only runs checks and tests. It does not deploy the server.

## Security invariants

- Every Qdrant search includes a tag filter derived from the caller's role. An empty filter denies the call.
- Clients do not query Qdrant or MinIO directly. Retrieval goes through the MCP server.
- Document text is read from PostgreSQL after the vector search, not from the Qdrant payload.
- Denied calls are written to the audit log as well as successful ones.
