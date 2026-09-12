"""Google Drive authentication.

Two credential types can reach the Drive API, and only one of them works for
this project's test data:

- **OAuth 2.0 installed-app flow (used here).** The user consents once in a
  browser and the refresh token is cached locally. This is the only way to read
  files in a *personal* "My Drive", because those files belong to the human
  account, not to any service identity.
- **Service account (fallback).** A service account has its own empty Drive.
  It can only see a personal folder if that folder was explicitly shared with
  the service account's email, or if a Workspace admin granted domain-wide
  delegation. Neither applies to a plain @gmail.com account, so this path
  exists for a future Workspace deployment rather than for the current test.

The scope is read-only on purpose: ingestion never needs to modify the source
of record, and a token that cannot write cannot corrupt the association's
documents even if it leaks.
"""

from __future__ import annotations

import logging
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google.oauth2.service_account import Credentials as ServiceAccountCredentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import Resource, build

logger = logging.getLogger(__name__)

SCOPES: tuple[str, ...] = ("https://www.googleapis.com/auth/drive.readonly",)


class CredentialsError(RuntimeError):
    """Raised with an actionable message when credentials cannot be loaded."""


def build_drive_service(
    *,
    client_secrets_path: Path | None,
    token_path: Path,
    service_account_path: Path | None = None,
    impersonate_subject: str | None = None,
) -> Resource:
    """Return an authenticated Drive v3 client.

    `cache_discovery=False` avoids the deprecated file-backed discovery cache,
    which warns noisily and is useless for a short-lived script.
    """
    credentials = _load_credentials(
        client_secrets_path=client_secrets_path,
        token_path=token_path,
        service_account_path=service_account_path,
        impersonate_subject=impersonate_subject,
    )
    return build("drive", "v3", credentials=credentials, cache_discovery=False)


def _load_credentials(
    *,
    client_secrets_path: Path | None,
    token_path: Path,
    service_account_path: Path | None,
    impersonate_subject: str | None,
):
    if client_secrets_path is not None and client_secrets_path.exists():
        return _oauth_credentials(client_secrets_path, token_path)

    if service_account_path is not None and service_account_path.exists():
        logger.warning(
            "Falling back to service-account credentials. A service account "
            "cannot read a personal My Drive unless the folder was shared with "
            "its client email."
        )
        credentials = ServiceAccountCredentials.from_service_account_file(
            str(service_account_path), scopes=list(SCOPES)
        )
        if impersonate_subject:
            credentials = credentials.with_subject(impersonate_subject)
        return credentials

    raise CredentialsError(
        "No Google credentials found.\n"
        f"  Expected an OAuth client at: {client_secrets_path}\n"
        f"  or a service account at:     {service_account_path}\n"
        "Create a Desktop-app OAuth client in Google Cloud Console, download "
        "the JSON, and save it at the first path. See "
        "docs/gdrive_ingestion_setup.md."
    )


def _oauth_credentials(client_secrets_path: Path, token_path: Path) -> Credentials:
    """Load a cached token, refresh it, or run the consent flow once."""
    credentials: Credentials | None = None

    if token_path.exists():
        try:
            credentials = Credentials.from_authorized_user_file(
                str(token_path), list(SCOPES)
            )
        except ValueError:
            logger.warning(
                "Cached token at %s is unreadable; re-running consent.", token_path
            )

    if credentials and credentials.valid:
        return credentials

    if credentials and credentials.expired and credentials.refresh_token:
        try:
            credentials.refresh(Request())
            _save_token(credentials, token_path)
            return credentials
        except Exception:
            logger.warning("Token refresh failed; re-running consent.", exc_info=True)

    flow = InstalledAppFlow.from_client_secrets_file(
        str(client_secrets_path), list(SCOPES)
    )
    # port=0 lets the OS pick a free loopback port for the redirect.
    credentials = flow.run_local_server(port=0, prompt="consent")
    _save_token(credentials, token_path)
    return credentials


def _save_token(credentials: Credentials, token_path: Path) -> None:
    """Cache the refresh token so later runs need no browser.

    The file is a live credential: it lives under `secrets/`, which is
    gitignored, and is written with owner-only permissions where the platform
    honours them.
    """
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(credentials.to_json(), encoding="utf-8")
    try:
        token_path.chmod(0o600)
    except (NotImplementedError, PermissionError, OSError):
        logger.debug("Could not tighten permissions on %s", token_path)


def authenticated_user(service: Resource) -> dict[str, str]:
    """Report which Google account the credentials belong to.

    Worth checking before an ingestion run: consenting with the wrong account
    is the most common reason a folder "cannot be found".
    """
    about = service.about().get(fields="user(emailAddress,displayName)").execute()
    user = about.get("user", {})
    return {
        "email": user.get("emailAddress", "unknown"),
        "name": user.get("displayName", "unknown"),
    }
