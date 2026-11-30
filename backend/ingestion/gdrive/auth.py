"""Google Drive authentication.

Credential sources, in the order they are tried:

1. **Inline authorized-user JSON** (`GOOGLE_OAUTH_TOKEN_JSON`). The contents of
   a token file produced by the browser flow elsewhere. Holds a refresh token,
   so it needs no browser and works on a headless server or CI runner.
2. **Inline service-account JSON** (`GOOGLE_SERVICE_ACCOUNT_JSON`). Also
   headless.
3. **OAuth 2.0 installed-app flow** with a cached token file. The user consents
   once in a browser; later runs reuse the cached refresh token. This is the
   only way to reach a *personal* "My Drive" from scratch, because those files
   belong to the human account, not to any service identity.
4. **Service-account file.** A service account has its own empty Drive. It can
   only see a personal folder that was explicitly shared with its client email,
   or when a Workspace admin granted domain-wide delegation.

The browser flow needs a browser on the *same machine* as the script: the
redirect goes to a loopback port that only that machine can reach. On a headless
host, options 1 and 2 are the way in, and the flow fails fast with instructions
rather than hanging on a browser that will never open.

The scope is read-only on purpose: ingestion never needs to modify the source
of record, and a token that cannot write cannot corrupt the association's
documents even if it leaks.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import webbrowser
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google.oauth2.service_account import Credentials as ServiceAccountCredentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import Resource, build

logger = logging.getLogger(__name__)

SCOPES: tuple[str, ...] = ("https://www.googleapis.com/auth/drive.readonly",)

HEADLESS_HELP = (
    "This machine has no browser, so the OAuth consent flow cannot run here.\n"
    "  Option A: run the flow once on your laptop, then copy the contents of\n"
    "            secrets/gdrive-token.json into the GOOGLE_OAUTH_TOKEN_JSON\n"
    "            environment variable on this machine.\n"
    "  Option B: create a service account, share the Drive folder with its\n"
    "            client email (read-only), and set GOOGLE_SERVICE_ACCOUNT_JSON.\n"
    "  See docs/gdrive_ingestion_setup.md."
)


class CredentialsError(RuntimeError):
    """Raised with an actionable message when credentials cannot be loaded."""


def build_drive_service(
    *,
    client_secrets_path: Path | None,
    token_path: Path,
    service_account_path: Path | None = None,
    impersonate_subject: str | None = None,
    token_json: str | None = None,
    service_account_json: str | None = None,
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
        token_json=token_json,
        service_account_json=service_account_json,
    )
    # Bound hung Drive TCP reads so one file cannot stall the whole ingest.
    import google_auth_httplib2
    import httplib2

    http = google_auth_httplib2.AuthorizedHttp(
        credentials, http=httplib2.Http(timeout=120)
    )
    return build("drive", "v3", http=http, cache_discovery=False)


def _load_credentials(
    *,
    client_secrets_path: Path | None,
    token_path: Path,
    service_account_path: Path | None,
    impersonate_subject: str | None,
    token_json: str | None,
    service_account_json: str | None,
):
    if token_json:
        logger.info("Using inline authorized-user credentials (headless).")
        return _refreshed(
            Credentials.from_authorized_user_info(
                _parse_json(token_json, "GOOGLE_OAUTH_TOKEN_JSON"), list(SCOPES)
            )
        )

    if service_account_json:
        logger.info("Using inline service-account credentials (headless).")
        return _service_account(
            ServiceAccountCredentials.from_service_account_info(
                _parse_json(service_account_json, "GOOGLE_SERVICE_ACCOUNT_JSON"),
                scopes=list(SCOPES),
            ),
            impersonate_subject,
        )

    if client_secrets_path is not None and client_secrets_path.exists():
        return _oauth_credentials(client_secrets_path, token_path)

    if token_path.exists():
        logger.info("Using cached token at %s (no client secrets present).", token_path)
        return _refreshed(
            Credentials.from_authorized_user_file(str(token_path), list(SCOPES))
        )

    if service_account_path is not None and service_account_path.exists():
        return _service_account(
            ServiceAccountCredentials.from_service_account_file(
                str(service_account_path), scopes=list(SCOPES)
            ),
            impersonate_subject,
        )

    raise CredentialsError(
        "No Google credentials found. Checked, in order:\n"
        "  GOOGLE_OAUTH_TOKEN_JSON      (inline token, works headless)\n"
        "  GOOGLE_SERVICE_ACCOUNT_JSON  (inline service account, headless)\n"
        f"  {client_secrets_path}  (OAuth client, needs a browser)\n"
        f"  {token_path}  (cached token)\n"
        f"  {service_account_path}  (service-account key)\n"
        "Create a Desktop-app OAuth client in Google Cloud Console and save the "
        "JSON at the third path, or set one of the environment variables above. "
        "See docs/gdrive_ingestion_setup.md."
    )


def _parse_json(raw: str, source: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CredentialsError(
            f"{source} is not valid JSON ({exc}). Paste the entire file "
            "contents, including the outer braces."
        ) from exc


def _service_account(credentials, impersonate_subject: str | None):
    logger.warning(
        "Service-account credentials in use. A service account cannot read a "
        "personal My Drive unless the folder was shared with its client email."
    )
    if impersonate_subject:
        return credentials.with_subject(impersonate_subject)
    return credentials


def _refreshed(credentials: Credentials) -> Credentials:
    """Exchange a refresh token for a live access token."""
    if credentials.valid:
        return credentials
    if not credentials.refresh_token:
        raise CredentialsError(
            "The supplied credentials are expired and carry no refresh token. "
            "Re-run the consent flow on a machine with a browser."
        )
    try:
        credentials.refresh(Request())
    except Exception as exc:
        raise CredentialsError(
            f"Could not refresh the Google credentials: {exc}. The token may "
            "have been revoked; re-run the consent flow to issue a new one."
        ) from exc
    return credentials


def browser_available() -> bool:
    """Whether a browser can plausibly be opened on this machine.

    The OAuth redirect targets a loopback port, so a browser on a *different*
    machine cannot complete the flow.
    """
    if os.name == "nt" or sys.platform == "darwin":
        return True
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return True
    try:
        webbrowser.get()
    except webbrowser.Error:
        return False
    return True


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
            try:
                _save_token(credentials, token_path)
            except OSError:
                # Headless hosts often mount the token read-only; the refreshed
                # access token is still usable for this process.
                logger.warning(
                    "Refreshed Google token but could not write %s (read-only?).",
                    token_path,
                )
            return credentials
        except Exception:
            logger.warning("Token refresh failed; re-running consent.", exc_info=True)

    if not browser_available():
        raise CredentialsError(HEADLESS_HELP)

    flow = InstalledAppFlow.from_client_secrets_file(
        str(client_secrets_path), list(SCOPES)
    )
    # port=0 lets the OS pick a free loopback port for the redirect. The URL is
    # printed as well as opened: the redirect only works from a browser on this
    # same machine, so seeing the URL makes a wrong-machine attempt obvious
    # instead of looking like a hang.
    credentials = flow.run_local_server(
        port=0,
        prompt="consent",
        authorization_prompt_message=(
            "Open this URL in a browser ON THIS MACHINE to grant read-only "
            "Drive access.\n"
            "Pick the @telecogresca account that owns the section folders "
            "(not a personal Gmail):\n{url}"
        ),
    )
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
