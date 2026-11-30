# Google Drive Ingestion — Credentials & First Run

Target for the first test: the folder **`documents/marti`** in the My Drive of **marticonstans@gmail.com**, including every subfolder.

## Which credential type, and why

Use an **OAuth 2.0 Desktop-app client**, not a service account.

A service account is an identity with *its own* empty Drive. It cannot see the files in a personal "My Drive" unless each folder is explicitly shared with the service account's email, or a Google Workspace admin grants domain-wide delegation. `marticonstans@gmail.com` is a personal account, so neither option applies. The OAuth flow instead asks *you* to consent in a browser, and the connector then acts with your own read access.

The requested scope is `drive.readonly`. Ingestion never modifies the source of record, and a token that cannot write cannot damage the originals even if the token file leaks.

## Part 1 — Create the OAuth client (Google Cloud Console, ~5 minutes)

1. Open <https://console.cloud.google.com/> and sign in as **marticonstans@gmail.com**. Confirm the account in the top-right avatar before continuing — consenting with the wrong account is the most common cause of "folder not found".
2. Create a project: click the project selector in the top bar → **New project** → name it `telecogresca-rag` → **Create**, then make sure it is the selected project.
3. Enable the API: search **"Google Drive API"** in the top search bar → open it → **Enable**.
4. Configure the consent screen: **APIs & Services → OAuth consent screen**.
   - User type: **External**, then **Create**.
   - App name: `Telecogresca RAG Ingestion`; support email and developer email: your own address. Save and continue.
   - **Scopes:** you can skip this step — the scope is requested by the script itself at run time.
   - **Test users:** click **Add users** and add `marticonstans@gmail.com`. This step is required. While the app is in "Testing" status, only listed test users may consent.
   - Save and return to the dashboard.
5. Create the credential: **APIs & Services → Credentials → Create credentials → OAuth client ID**.
   - Application type: **Desktop app** (this is what enables the loopback redirect the script uses).
   - Name: `telecogresca-ingestion-desktop` → **Create**.
6. In the dialog, click **Download JSON**. You get a file named something like `client_secret_1234-abcd.apps.googleusercontent.com.json`.

## Part 2 — Place the file and configure the project

7. Move the downloaded JSON into the project's `secrets/` folder and rename it exactly:

   ```
   C:\Users\marti\Documents\TFG\secrets\gdrive-oauth-client.json
   ```

   In PowerShell, adjusting the source name to match your download:

   ```powershell
   Move-Item "$env:USERPROFILE\Downloads\client_secret_*.json" `
             "C:\Users\marti\Documents\TFG\secrets\gdrive-oauth-client.json"
   ```

8. Nothing else to configure — `.env` already points at that path:

   ```
   GOOGLE_OAUTH_CLIENT_SECRETS=secrets/gdrive-oauth-client.json
   GOOGLE_OAUTH_TOKEN_PATH=secrets/gdrive-token.json
   GDRIVE_ACCOUNT_EMAIL=marticonstans@gmail.com
   GDRIVE_FOLDER_PATH=documents/marti
   ```

   Both `secrets/` and `.env` are gitignored, verified with `git check-ignore`. The OAuth client JSON and the token file must never be committed.

## Part 3 — Run the ingestion test

The virtual environment at `.venv` already has every dependency installed.

9. **Dry run first** — discovery only, no downloads. This confirms authentication and that the folder path resolves:

   ```powershell
   cd C:\Users\marti\Documents\TFG
   .\.venv\Scripts\python.exe backend\scripts\test_gdrive_ingestion.py --list-only
   ```

   A browser tab opens the first time. Choose **marticonstans@gmail.com**, and on the "Google hasn't verified this app" screen click **Advanced → Go to Telecogresca RAG Ingestion (unsafe)** — expected for an app in Testing status that you just created yourself. Grant the read-only permission. The refresh token is then cached at `secrets/gdrive-token.json`, so later runs need no browser.

   Expected output: the authenticated email, the resolved folder ID, and one `found ...` line per file.

10. **Full run** — download, extract, and write artifacts:

    ```powershell
    .\.venv\Scripts\python.exe backend\scripts\test_gdrive_ingestion.py
    ```

    Start with a subset if the folder is large:

    ```powershell
    .\.venv\Scripts\python.exe backend\scripts\test_gdrive_ingestion.py --limit 5
    ```

11. **Inspect the results** in `data/ingestion_test/` (gitignored):

    | Path | Contents |
    | :--- | :--- |
    | `manifest.jsonl` | One traceability record per document |
    | `extracted/<id>.json` | Same record per document, pretty-printed |
    | `raw/<id>__<name>` | Exact bytes downloaded from Drive |
    | `summary.json` | Counts plus per-file outcome |

    ```powershell
    Get-Content data\ingestion_test\summary.json
    ```

## What the connector does with each file type

| Drive type | Fetched as | Parser | Block granularity |
| :--- | :--- | :--- | :--- |
| Google Doc | DOCX export | `python-docx` | Paragraph, with heading context |
| Google Sheet | XLSX export | `pandas` + `openpyxl` | Every sheet; each row tagged `[Pestanya: …]` |
| Google Slides / Drawing | PDF export | `pdfplumber` | Page |
| PDF | Direct | `pdfplumber` | Page |
| DOCX | Direct | `python-docx` | Paragraph |
| DOC (Word 97-2003) | Direct | `olefile` + piece table | Paragraph |
| ODT (LibreOffice) | Direct | `zipfile` + `ElementTree` | Paragraph, heading, note, table |
| RTF | Direct | control-word stripper | Paragraph |
| XLSX | Direct | `pandas` + `openpyxl` | Every sheet; each row tagged `[Pestanya: …]` |
| XLS (Excel 97-2003) | Direct | `pandas` + `xlrd` | Every sheet; each row tagged `[Pestanya: …]` |
| TXT / MD / CSV | Direct | encoding-detected decode | Paragraph |
| HTML | Direct | `beautifulsoup4` | Element |

Legacy `.doc` needs no external converter: the format is an OLE2 container, so the
text is read directly from its piece table. A file *named* `.doc` that actually
holds DOCX or RTF bytes is detected from its signature and routed accordingly,
since renamed files are common in real Drive folders.

Two kinds of text are deliberately left out, because indexing them would let the
assistant quote things the document does not say: Word field *instructions* (the
`HYPERLINK "http://…"` formula behind a link caption) and ODF tracked-change
deletions (sentences the author removed). Footnotes and comments are kept, but as
their own blocks rather than spliced into the sentence that references them.

Spanish DNI and NIE numbers are replaced with `[DNI_REDACTAT]` as soon as a
file is extracted, and again when blocks are chunked, so an identifier cannot
reach Qdrant. Only values whose control letter matches the official check are
redacted; a bare budget figure is left alone. Spreadsheet rows are written as
`Column: value` pairs so a chunk still names the column it came from.

Shortcuts are skipped (following them would ingest the same document twice under two paths, breaking deduplication). Google Forms and Sites have no export format and are skipped with a reason. Google-native exports are capped by the API at 10 MB.

## Traceability guarantee

Text is never extracted as one flat string. Each block carries a `locator` pointing at its exact position in the source, so a later citation can name the page or section rather than just the file. Each record maps directly onto the schema:

| Record field | Destination column |
| :--- | :--- |
| `source.drive_file_id` | `documents.external_id` |
| `source.source_uri` | `documents.source_uri` |
| `source.sha256` | `documents.file_hash_sha256` |
| `source.modified_time` | `documents.external_modified_at` |
| `source.effective_mime_type` | `documents.mime_type` |
| `blocks[].heading` | `document_chunks.section_heading` |
| `blocks[].locator` | Citation payload on the Qdrant point |

`source_type` is fixed to `google_drive`, which together with `external_id` matches the unique index in `002_ingestion_schema.sql` and makes re-runs idempotent.

## Running on a machine with no browser

The consent flow needs a browser on the *same machine* as the script: the OAuth
redirect targets a loopback port that only that machine can reach. Opening the
URL on your laptop while the script waits on a server will never complete.

Two headless-friendly credential sources exist, and both take precedence over
the file paths above:

| Variable | Contents | When to use |
| :--- | :--- | :--- |
| `GOOGLE_OAUTH_TOKEN_JSON` | Whole contents of `secrets/gdrive-token.json` | You already consented on a machine with a browser |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Whole contents of a service-account key | No browser anywhere; folder is shared with the service account |

For the service-account route, share the target folder with the service
account's `client_email` (Viewer is enough) — a service account cannot otherwise
see a personal My Drive.

Both hold live credentials. Prefer injecting them as a secret in the execution
environment over writing them into a file that might get committed.

## Troubleshooting

| Symptom | Cause and fix |
| :--- | :--- |
| `No Google credentials found` | The JSON is not at `secrets/gdrive-oauth-client.json`, or has a different name. |
| `access_denied` in the browser | `marticonstans@gmail.com` is not in **Test users** on the consent screen. |
| `No folder named 'documents'` | Consented with a different Google account, or the folder sits elsewhere. Run with `--folder-path "<actual path>"`, or try `--list-only --folder-path ""` to list the Drive root. |
| `2 folders named 'marti' share the same parent` | Two folders have the same name and parent. Rename one, or set `GDRIVE_FOLDER_ID`. |
| Warning about the authenticated account | You consented as someone else. Delete `secrets/gdrive-token.json` and re-run. |
| `no extractable text` warnings | Scanned PDFs with no text layer. They need OCR, which is out of scope for this test; the file is reported rather than silently dropped. |

## Next step: loading into the stack

This run writes only to local files. Persisting them into MinIO, PostgreSQL, and
Qdrant is a separate script over the same artifact directory:

```powershell
.\.venv\Scripts\python.exe backend\scripts\load_ingested_data.py --dry-run
.\.venv\Scripts\python.exe backend\scripts\load_ingested_data.py
```

See [`loading_into_the_stack.md`](loading_into_the_stack.md) for the schema
migration it needs, how the RBAC tag is assigned, and why re-running it is safe.
