"""Load runtime configuration from environment variables (no I/O side effects).

Data-layer and ingestion settings live here. MCP resource-server settings are
separate, in `mcp_server.config`, because they are read with an `MCP_` prefix
and belong to the authorization boundary rather than the data layer.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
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
    gdrive_folder_path: str = "documents/marti"
    gdrive_folder_id: str = ""
    gdrive_shared_drive_id: str = ""

    ingest_output_dir: str = "data/ingestion_test"

    imap_host: str = ""
    imap_port: int = 993
    imap_user: str = ""
    imap_password: str = ""


def get_settings() -> Settings:
    return Settings()
