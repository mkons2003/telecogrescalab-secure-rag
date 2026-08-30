# TelecogRescaLab Secure RAG

Bachelor's thesis (TFG) project — FIB, UPC Barcelona. A **security-by-design RAG assistant** for Telecogresca association documents (meeting minutes and mailing lists), with RBAC-aware retrieval.

This repository currently covers **Phase 1**: infrastructure, schema, and Python package scaffolding. Ingestion ETL is not implemented yet.

## Architecture

Hybrid stack with a clear split of workloads:

| Layer | Technology | Role |
| :--- | :--- | :--- |
| Relational core | PostgreSQL 16 | Users, RBAC, document registry, email metadata, audit logs |
| Vector store | Qdrant | Chunk embeddings with **payload pre-filtering** for RBAC |
| Object storage | MinIO | Raw PDF / DOCX / EML blobs |
| Backend | Python 3.11 | Ingestion worker (Phase 2) + FastAPI query API (Phase 4) |

**Ingestion sources (planned):** Google Drive (minutes) and Gmail API / IMAP (emails) → deterministic cleaners → chunk & embed → PostgreSQL + Qdrant + MinIO.

See `database_architecture.md` and `implementation_plan.md` for the full design and roadmap.

## Project layout

```
.
├── backend/                 # Python application root (Docker build context)
│   ├── app/                 # FastAPI (Phase 4)
│   ├── config/              # Environment-backed settings
│   ├── db/                  # PostgreSQL / Qdrant / MinIO clients (Phase 2)
│   ├── ingestion/
│   │   ├── gdrive/          # Google Drive connector
│   │   ├── gmail/           # Gmail / IMAP connector
│   │   ├── cleaners/        # Regex / rule-based cleaning
│   │   ├── chunking/        # Token-aware splitting
│   │   ├── embedding/       # OpenAI embeddings
│   │   └── worker.py        # Worker entrypoint (placeholder)
│   ├── Dockerfile
│   ├── requirements.txt
│   └── pyproject.toml
├── db/init/                 # PostgreSQL bootstrap SQL (mounted into Compose)
├── secrets/                 # Credential files (gitignored; `.gitkeep` only)
├── docker-compose.yml       # postgres, qdrant, minio
├── .env.example
└── docs (architecture + implementation plan)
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

3. Optional Python venv for later worker development:

   ```bash
   python -m venv .venv
   .venv\Scripts\activate          # Windows
   pip install -r backend/requirements.txt
   ```

Do not run ingestion jobs until Phase 2 connectors are implemented.

## Security invariants (design)

- Every Qdrant search must include an RBAC-derived metadata filter (pre-filter, not post-filter).
- Qdrant is internal to the backend network in production; clients never query it directly.
- Raw PII must not be sent to the LLM (Presidio masking in Phase 4).
- Audit logs in PostgreSQL are append-oriented (GDPR Art. 30).
