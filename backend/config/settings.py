"""Load runtime configuration from environment variables (no I/O side effects).

Data-layer and ingestion settings live here. MCP resource-server settings are
separate, in `mcp_server.config`, because they are read with an `MCP_` prefix
and belong to the authorization boundary rather than the data layer.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_REPO_ENV if _REPO_ENV.is_file() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "telecogrescalab"
    postgres_user: str = "app_user"
    pg_password: str = ""

    qdrant_host: str = "localhost"
    qdrant_port: int = 6333

    minio_endpoint: str = "localhost:9000"
    minio_user: str = "admin"
    minio_password: str = ""
    minio_bucket: str = "telecogrescalab-raw"

    openai_api_key: str = ""
    anthropic_api_key: str = ""
    jwt_secret: str = ""

    # Google Drive. Paths are relative to the repository root.
    google_oauth_client_secrets: str = "secrets/gdrive-oauth-client.json"
    google_oauth_token_path: str = "secrets/gdrive-token.json"
    google_application_credentials: str = "secrets/google-service-account.json"

    # Inline credential JSON for hosts with no browser and no mounted secrets
    # (cloud runners, CI). These take precedence over the paths above.
    google_oauth_token_json: str = ""
    google_service_account_json: str = ""
    gdrive_account_email: str = ""
    gdrive_folder_path: str = "TFG/TELECOGRESCA-RAG"
    gdrive_folder_id: str = ""
    gdrive_shared_drive_id: str = ""

    ingest_output_dir: str = "data/ingestion_test"

    # ── Loading: chunking, embedding, and the RBAC tag ───────────────────
    qdrant_collection: str = "telecogresca_chunks"
    embedding_model: str = "text-embedding-3-small"
    # 0 keeps the model's native width; text-embedding-3-* can be shortened.
    embedding_dimensions: int = 0
    embedding_batch_size: int = 64
    # ~200 words. Short enough that an exact name is not diluted in a page,
    # with a small overlap so a cut sentence survives into the next chunk.
    chunk_max_tokens: int = 256
    chunk_overlap_tokens: int = 24
    # First stage returns this many fused candidates; the local reranker keeps
    # retrieval_top_k of them for the generator. Wider net so multi-doc answers
    # (actes + pressupostos) are not truncated before the cross-encoder.
    retrieval_candidates: int = 80
    retrieval_top_k: int = 12
    # FlashRank cross-encoder. On the Catalan stage questions MiniLM ranked the
    # right document higher than ms-marco-MultiBERT-L-12, and ran 2.5x faster.
    # Kept local: query text never leaves Estornell for rerank.
    rerank_model: str = "ms-marco-MiniLM-L-12-v2"
    # Answer writer. `ollama` keeps prompts+chunks on-box; `openai` is fallback.
    chat_provider: str = "ollama"
    chat_model: str = "qwen2.5:7b-instruct"
    ollama_base_url: str = "http://ollama:11434/v1"
    # Lexicon expansion before hybrid search (local, no API).
    retrieval_expand_query: bool = True
    # Points per Qdrant upsert. The HTTP body is capped at 32 MiB; a wide
    # spreadsheet must not go in a single request.
    qdrant_upsert_batch_size: int = 100

    # Tag assigned when no folder rule matches. Must stay the most restrictive
    # tag available: an unclassified document should be readable by nobody
    # rather than by everybody.
    ingest_default_tag: str = "restricted"
    # Optional `folder=tag` rules, first match wins, e.g. "actes=internal".
    ingest_tag_rules: str = ""

    imap_host: str = ""
    imap_port: int = 993
    imap_user: str = ""
    imap_password: str = ""
    imap_mailbox: str = "INBOX"
    # Section address book. Copy config/mail_addresses.example.json and edit it.
    mail_address_book: str = "config/mail_addresses.json"
    mail_max_attachment_bytes: int = 8 * 1024 * 1024


def get_settings() -> Settings:
    return Settings()
