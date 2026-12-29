# Continuous integration (for technical review)

This repository runs automated tests on every push to `main` and on every pull request that targets `main`. The workflow lives in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml).

## What it proves

| Job | Scope | External services |
| :--- | :--- | :--- |
| **Lint** | Static analysis with Ruff (`ruff check .`, version pinned in `backend/requirements-dev.txt`) | None |
| **Unit tests** | RBAC, ingestion logic, retrieval, PII redaction, trial UI helpers | None. Qdrant runs in memory; object storage is a test double. |
| **Integration tests** | Document load path against real PostgreSQL (migrations, chunks, tag grants) | Temporary PostgreSQL 16 started only for the job |

## Design choices

- **Python 3.11**, aligned with `backend/Dockerfile`.
- **`working-directory: backend`** so imports match local development (`pytest` from `backend/`).
- **Fail-closed in CI**: if PostgreSQL is unreachable while `CI=true` or `LOADER_TEST_DSN` is set, integration tests **fail**; they are not skipped.
- **No deployment**, no production secrets, no connection to the association server. Credentials in the workflow are throwaway and exist only for the job database.
- **Concurrency**: newer runs on the same branch cancel in-flight runs.

## Run locally

```bash
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
cd backend && ruff check .
cd backend && pytest
```

Integration tests need PostgreSQL. Without a server they are skipped locally unless you set `LOADER_TEST_DSN` (then connection failure fails the run).

## What this does *not* do (yet)

- Coverage reporting or deployment to production.
- OpenAI or Google Drive calls in CI (those paths are covered by unit tests with doubles).