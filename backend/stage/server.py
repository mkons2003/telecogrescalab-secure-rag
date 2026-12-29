"""Web the association uses to try the assistant and rate each answer.

The browser only talks to this process. Each question is forwarded to the MCP
server with a two-minute token that names the Google account and the role they
picked. Document grants still come from PostgreSQL. The Drive corpus is the one
already loaded; this app does not ingest.

    python -m stage.server
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

from config.settings import get_settings  # noqa: E402
from ingestion.loading import postgres_registry  # noqa: E402
from mcp_server.auth.stage_tokens import sign_stage_token  # noqa: E402
from stage.groups import group_labels, sections_from_groups  # noqa: E402
from stage.session import Session, seal, unseal  # noqa: E402

logger = logging.getLogger("stage")

STATIC = Path(__file__).resolve().parent / "static"
AVATARS = REPO_ROOT / "data" / "stage_avatars"
PHOTO_TYPES = {
    b"\xff\xd8\xff": ".jpg",
    b"\x89PNG": ".png",
    b"RIFF": ".webp",
    b"GIF8": ".gif",
}
MAX_PHOTO_BYTES = 2_500_000
COOKIE = "stage_session"
REVIEW_COOKIE = "stage_review"
VERDICTS = ("correct", "incorrect", "incomplete", "unknown", "leak")
INCIDENT_KINDS = ("dni", "leak", "other")
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"

app = FastAPI(title="Telecogresca stage")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class RoleBody(BaseModel):
    role: str = Field(min_length=1, max_length=64)
    code: str = Field(default="", max_length=80)


class ProbeRoleBody(BaseModel):
    """Pick a section role for RBAC probes. Empty clears the probe."""

    role: str = Field(default="", max_length=64)
    code: str = Field(default="", max_length=80)


class ChatBody(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    with_mote: str = Field(default="", max_length=80)


class HideChatBody(BaseModel):
    with_mote: str = Field(min_length=1, max_length=80)


class AskBody(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    follow_up: bool = False
    conversation_id: str = ""
    conversation_turn: int = Field(default=1, ge=1, le=100)
    previous_query: str = ""
    previous_answer: str = ""
    previous_chunk_ids: list[str] = Field(default_factory=list)


class FeedbackBody(BaseModel):
    audit_id: int = Field(ge=1)
    verdict: str
    comment: str = Field(default="", max_length=2000)


class IncidentBody(BaseModel):
    kind: str
    detail: str = Field(min_length=3, max_length=4000)
    audit_id: int | None = None
    document_id: str = ""
    filename: str = ""


class CodeBody(BaseModel):
    code: str = Field(default="", max_length=80)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _public_url() -> str:
    return _env("STAGE_PUBLIC_URL", "http://127.0.0.1:8090").rstrip("/")


def _domain() -> str:
    return _env("STAGE_ALLOWED_DOMAIN", "telecogresca.com").casefold().lstrip("@")


def _secret(name: str) -> str:
    return _env(name)


def _mcp_url() -> str:
    return _env("STAGE_MCP_URL", "http://127.0.0.1:8082/mcp").rstrip("/")


def _session_secret() -> str:
    return _secret("STAGE_SESSION_SECRET") or _secret("STAGE_TOKEN_SECRET")


def _security_probe_emails() -> set[str]:
    """Accounts allowed to temporarily ask as another section (RBAC checks)."""
    raw = _env("STAGE_SECURITY_PROBE_EMAILS", "broquil@telecogresca.com")
    return {part.strip().casefold() for part in raw.split(",") if part.strip()}


def _security_probe_allowed(email: str) -> bool:
    return email.casefold() in _security_probe_emails()


def _read_session(request: Request) -> Session | None:
    raw = request.cookies.get(COOKIE, "")
    session = unseal(raw, _session_secret()) if raw else None
    if session is None or not _auth_proxy_on():
        return session
    email = _proxy_email(request)
    if email is None or email != session.email:
        return None
    try:
        groups = _proxy_groups(request)
        if groups:
            # Trust Google groups when oauth2-proxy actually sent some.
            home_role = _role_from_groups(groups)
        else:
            # Groups empty (Directory API off/broken): keep a manually chosen
            # section from /api/role instead of forcing totgresca every request.
            home_role = (session.role or "").strip().casefold()
    except Exception:
        logger.exception("Cannot map Google groups to sections")
        return None
    named = _named_session(session.email, session.name, home_role)
    if not _security_probe_allowed(named.email):
        return named
    probe = (session.probe_role or "").strip().casefold()
    if not probe:
        return Session(
            email=named.email, name=named.name, role=home_role, probe_role=""
        )
    return Session(
        email=named.email, name=named.name, role=probe, probe_role=probe
    )


def _cookie(response, session: Session) -> None:
    response.set_cookie(
        COOKIE,
        seal(session, _session_secret()),
        httponly=True,
        samesite="lax",
        secure=_public_url().startswith("https://"),
        max_age=60 * 60 * 24 * 7,
        path="/",
    )


def _copy_text(body: str) -> str | None:
    """A leading slash marks a message the kapo can tap to copy."""
    text = body.lstrip()
    if not text.startswith("/"):
        return None
    payload = text[1:].strip()
    return payload or None


def _dm_room(left: str, right: str) -> str:
    first, second = sorted((left.casefold(), right.casefold()))
    return f"dm:{first}|{second}"


def _dm_partner(room: str, email: str) -> str | None:
    if not room.startswith("dm:"):
        return None
    parts = room[3:].split("|", 1)
    if len(parts) != 2 or email.casefold() not in parts:
        return None
    return parts[0] if parts[1] == email.casefold() else parts[1]


def _mote_from_email(email: str) -> str:
    """The kapo name is the whole mailbox, the part before @."""
    local = email.split("@", 1)[0].strip().casefold()
    if not local or len(local) > 80:
        raise ValueError("El correu no té mote.")
    return local


def _open_identity(name: str, email: str) -> tuple[str, str] | str:
    clean_name = " ".join(name.split())
    clean_email = email.strip().casefold()
    if len(clean_name) < 2 or len(clean_name) > 80:
        return "Escriu el teu mote."
    domain = clean_email.split("@")[-1] if "@" in clean_email else ""
    if "@" not in clean_email or "." not in domain or len(clean_email) > 255:
        return "Escriu un correu vàlid."
    return clean_name, clean_email


def _junta_code_matches(code: str) -> bool:
    return _code_matches(_env("STAGE_JUNTA_CODE"), code)


def _review_code_matches(code: str) -> bool:
    return _code_matches(_env("STAGE_REVIEW_CODE"), code)


# Sections that need a shared secret when picked manually (not from Google groups).
_SECTION_CODE_ENV = {
    "junta": "STAGE_JUNTA_CODE",
    "musica": "STAGE_MUSICA_CODE",
    "it": "STAGE_IT_CODE",
}


def _section_needs_code(role_name: str, *, sees_all: bool = False) -> bool:
    role = (role_name or "").strip().casefold()
    if sees_all or role == "junta":
        return True
    return role in _SECTION_CODE_ENV


def _section_code_matches(role_name: str, code: str, *, sees_all: bool = False) -> bool:
    role = (role_name or "").strip().casefold()
    if sees_all or role == "junta":
        return _junta_code_matches(code)
    env_name = _SECTION_CODE_ENV.get(role)
    if not env_name:
        return True
    return _code_matches(_env(env_name), code)


def _code_matches(expected: str, code: str) -> bool:
    given = code.strip()
    if not expected or not given:
        return False
    left = expected.encode("utf-8")
    right = given.encode("utf-8")
    # compare_digest raises on length mismatch; treat that as a failed check.
    if len(left) != len(right):
        return False
    return hmac.compare_digest(left, right)


def _is_reviewer(request: Request) -> bool:
    raw = request.cookies.get(REVIEW_COOKIE, "")
    session = unseal(raw, _session_secret()) if raw else None
    return session is not None and session.role == "reviewer"


def _uuid_or_none(value: str) -> str | None:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None


def _ensure_stage_subject(role_key: str) -> None:
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        postgres_registry.ensure_stage_subject(conn, role_key)
        conn.commit()


def _stage_token(session: Session) -> str:
    secret = _secret("STAGE_TOKEN_SECRET")
    if not secret:
        raise RuntimeError("Falta STAGE_TOKEN_SECRET.")
    if _auth_proxy_on():
        _ensure_stage_subject(session.role)
    return sign_stage_token(
        secret=secret,
        role=session.role,
        tester_email=session.email,
        audience=_mcp_url(),
    )


def _allowed_email(email: str, hosted_domain: str) -> bool:
    domain = _domain()
    if hosted_domain and hosted_domain.casefold() != domain:
        return False
    return email.casefold().endswith("@" + domain)


def _auth_proxy_on() -> bool:
    return _env("STAGE_AUTH_PROXY", "false").casefold() in {"1", "true", "yes"}


TRIAL_ENDED_MESSAGE = (
    "La prova ja ha acabat. Moltes gràcies per provar-ho. "
    "De moment no es faran més proves."
)


def _trial_ended() -> bool:
    return _env("STAGE_TRIAL_ENDED", "false").casefold() in {"1", "true", "yes"}


def _ask_paused() -> bool:
    if _trial_ended():
        return True
    return _env("STAGE_ASK_PAUSED", "false").casefold() in {"1", "true", "yes"}


def _ask_paused_message() -> str:
    if _trial_ended():
        custom = _env("STAGE_ASK_PAUSED_MESSAGE", "").strip()
        return custom or TRIAL_ENDED_MESSAGE
    return (
        _env(
            "STAGE_ASK_PAUSED_MESSAGE",
            "estic en arreglant unes cosetes, més tard seguiu preguntant porfa❤️",
        ).strip()
        or "estic en arreglant unes cosetes, més tard seguiu preguntant porfa❤️"
    )


def _points_frozen() -> bool:
    if _trial_ended():
        return True
    return _env("STAGE_POINTS_FROZEN", "false").casefold() in {"1", "true", "yes"}


def _points_cutoff() -> str | None:
    """Only events at or before this instant count while points are frozen."""
    if not _points_frozen():
        return None
    raw = _env("STAGE_POINTS_CUTOFF", "").strip()
    return raw or None


def _section_pick_allowed() -> bool:
    """Manual section choice while Google group lookup is unavailable."""
    return _env("STAGE_ALLOW_SECTION_PICK", "false").casefold() in {
        "1",
        "true",
        "yes",
    }


def _email_from_proxy(header: str) -> str | None:
    """Email set by oauth2-proxy. Ignored until that proxy is the only door in."""
    if not _auth_proxy_on():
        return None
    email = header.strip().casefold()
    if email and _allowed_email(email, ""):
        return email
    return None


def _header(request: Request, *names: str) -> str:
    for name in names:
        value = request.headers.get(name, "").strip()
        if value:
            return value
    return ""


def _proxy_email(request: Request) -> str | None:
    return _email_from_proxy(_header(request, "x-forwarded-email", "x-auth-request-email"))


def _proxy_groups(request: Request) -> list[str]:
    if not _auth_proxy_on():
        return []
    raw = _header(request, "x-forwarded-groups", "x-auth-request-groups")
    return [part.strip() for part in raw.split(",") if part.strip()]


def _role_from_groups(groups: list[str]) -> str:
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        roles = postgres_registry.list_role_flags(conn)
    return sections_from_groups(groups, roles)


def _named_session(email: str, current_name: str, role: str) -> Session:
    """Behind Google, the visible name is the mailbox and cannot be chosen."""
    if not _auth_proxy_on():
        return Session(email=email, name=current_name, role=role)
    mote = _mote_from_email(email)
    if current_name != mote:
        try:
            _save_profile(email, mote, None)
        except Exception:
            logger.exception("Cannot store the mote")
    return Session(email=email, name=mote, role=role)


def _profile_photo(email: str) -> str | None:
    settings = get_settings()
    try:
        with postgres_registry.connect(settings) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT photo_name FROM stage_profiles WHERE tester_email = %s",
                (email,),
            )
            row = cur.fetchone()
    except Exception:
        logger.exception("Cannot read the profile photo")
        return None
    if row is None or not row[0]:
        return None
    return f"/avatars/{row[0]}"


def _session_view(session: Session, groups: list[str]) -> dict:
    sees_all = session.role == "junta"
    sections = [] if sees_all or session.role in {"", "totgresca"} else session.role.split("+")
    probe = _security_probe_allowed(session.email)
    home_role = ""
    if probe:
        try:
            home_role = _role_from_groups(groups)
        except Exception:  # noqa: BLE001 - broken group headers should not break /api/me
            home_role = ""
    return {
        "email": session.email,
        "name": session.name,
        "photo": _profile_photo(session.email),
        "role": session.role,
        "sections": sections,
        "sees_all": sees_all,
        "groups": group_labels(groups),
        "security_probe": probe,
        "home_role": home_role,
        "probe_role": session.probe_role or "",
    }


@app.get("/", response_class=HTMLResponse)
@app.get("/revisio", response_class=HTMLResponse)
def index() -> HTMLResponse:
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(page)


@app.get("/api/config")
def public_config(request: Request) -> dict:
    proxy = _auth_proxy_on()
    email = _proxy_email(request) or ""
    return {
        "domain": _domain(),
        "google": (not proxy) and bool(_secret("STAGE_GOOGLE_CLIENT_ID") and _secret("STAGE_GOOGLE_CLIENT_SECRET")),
        "auth_proxy": proxy,
        "email": email,
        "dev_login": _env("STAGE_ALLOW_DEV_LOGIN", "false").casefold() in {"1", "true", "yes"},
        "junta_code": bool(_env("STAGE_JUNTA_CODE")),
        "security_probe": bool(email) and _security_probe_allowed(email),
        "ask_paused": _ask_paused(),
        "ask_paused_message": _ask_paused_message() if _ask_paused() else "",
        "trial_ended": _trial_ended(),
        "points_frozen": _points_frozen(),
        "allow_section_pick": _section_pick_allowed(),
    }


def _enter_from_proxy(request: Request) -> Session | JSONResponse:
    """Open a session from the Google account. The mote is the mailbox."""
    email = _proxy_email(request)
    if email is None:
        return JSONResponse({"email": None}, status_code=401)
    try:
        groups = _proxy_groups(request)
        # Empty groups → empty role so the UI can ask for a section pick.
        role = _role_from_groups(groups) if groups else ""
        mote = _mote_from_email(email)
        _save_profile(email, mote, None)
    except Exception:
        logger.exception("Cannot open a session from Google")
        return JSONResponse({"error": "No s'han pogut llegir les seccions."}, status_code=503)
    return Session(email=email, name=mote, role=role)


@app.get("/api/me")
def me(request: Request) -> JSONResponse:
    session = _read_session(request)
    if session is None and _auth_proxy_on():
        opened = _enter_from_proxy(request)
        if isinstance(opened, JSONResponse):
            return opened
        session = opened
    if session is None:
        return JSONResponse({"email": None}, status_code=401)
    response = JSONResponse(_session_view(session, _proxy_groups(request)))
    if _auth_proxy_on():
        _cookie(response, session)
    return response


@app.post("/api/profile")
async def update_profile(request: Request) -> JSONResponse:
    """Replace the ranking photo. The mote stays the mailbox name."""
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    form = await request.form()
    try:
        photo_name = await _store_photo(session.email, form.get("photo"))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if photo_name is None:
        return JSONResponse({"error": "Tria una foto."}, status_code=400)
    _save_profile(session.email, session.name, photo_name)
    return JSONResponse({"name": session.name, "photo": f"/avatars/{photo_name}"})


def _chat_schema(conn) -> None:
    postgres_registry.apply_section_rbac_schema(conn)
    conn.commit()


def _message_row(row, viewer: str) -> dict:
    email, name, photo, message_id, body, created = row
    return {
        "id": int(message_id),
        "name": name,
        "photo": f"/avatars/{photo}" if photo else None,
        "mine": email.casefold() == viewer,
        "body": body,
        "copy": _copy_text(body),
        "at": created.isoformat(),
    }


def _messages(cur, room: str, viewer: str, after: int) -> list[dict]:
    cur.execute(
        """
        SELECT m.sender_email,
               COALESCE(pr.display_name, split_part(m.sender_email, '@', 1)),
               pr.photo_name,
               m.message_id,
               m.body,
               m.created_at
          FROM stage_messages m
          LEFT JOIN stage_profiles pr ON pr.tester_email = m.sender_email
         WHERE m.room = %s AND m.message_id > %s
         ORDER BY m.message_id
         LIMIT 200
        """,
        (room, after),
    )
    return [_message_row(row, viewer) for row in cur.fetchall()]


def _person(cur, mote: str) -> tuple[str, str | None] | None:
    cur.execute(
        """
        SELECT tester_email, photo_name
          FROM stage_profiles
         WHERE lower(display_name) = %s
        """,
        (mote.casefold(),),
    )
    row = cur.fetchone()
    if row is None:
        return None
    return str(row[0]), row[1]


@app.get("/api/chats")
def chat_list(request: Request) -> JSONResponse:
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        _chat_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT m.room, m.body, m.created_at, m.message_id
                  FROM stage_messages m
                  JOIN (
                        SELECT room, MAX(message_id) AS message_id
                          FROM stage_messages
                         GROUP BY room
                       ) last ON last.message_id = m.message_id
                """
            )
            rows = cur.fetchall()
            cur.execute(
                "SELECT room FROM stage_chat_hidden WHERE tester_email = %s",
                (session.email,),
            )
            hidden = {str(room) for (room,) in cur.fetchall()}
            talks = [{
                "id": "general",
                "title": "General",
                "kind": "general",
                "preview": "",
                "at": None,
            }]
            for room, body, created, _message_id in rows:
                if room == "general":
                    talks[0]["preview"] = body
                    talks[0]["at"] = created.isoformat()
                    continue
                partner = _dm_partner(room, session.email)
                if partner is None or room in hidden:
                    continue
                found = _person(cur, _mote_from_email(partner))
                photo = found[1] if found else None
                talks.append({
                    "id": _mote_from_email(partner),
                    "title": _mote_from_email(partner),
                    "kind": "dm",
                    "preview": body,
                    "at": created.isoformat(),
                    "photo": f"/avatars/{photo}" if photo else None,
                })
    rest = sorted(talks[1:], key=lambda item: item["at"] or "", reverse=True)
    return JSONResponse({"chats": [talks[0], *rest]})


@app.get("/api/chats/people")
def chat_people(request: Request, q: str = "") -> JSONResponse:
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    query = q.strip().casefold()
    if len(query) < 1:
        return JSONResponse({"people": []})
    safe = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        _chat_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT display_name, photo_name
                  FROM stage_profiles
                 WHERE lower(display_name) LIKE %s ESCAPE '\\'
                   AND tester_email <> %s
                 ORDER BY display_name
                 LIMIT 20
                """,
                (safe + "%", session.email),
            )
            people = [
                {
                    "mote": name,
                    "photo": f"/avatars/{photo}" if photo else None,
                }
                for name, photo in cur.fetchall()
            ]
    return JSONResponse({"people": people})


@app.get("/api/chats/messages")
def chat_messages(request: Request, with_mote: str = "", after: int = 0) -> JSONResponse:
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        _chat_schema(conn)
        with conn.cursor() as cur:
            room = _chat_room(cur, session.email, with_mote)
            if room is None:
                return JSONResponse({"error": "Aquest kapo no ha entrat encara."}, status_code=404)
            if after <= 0 and room != "general":
                cur.execute(
                    "DELETE FROM stage_chat_hidden WHERE tester_email = %s AND room = %s",
                    (session.email, room),
                )
            found = _messages(cur, room, session.email, max(after, 0))
        conn.commit()
    return JSONResponse({"messages": found})


@app.post("/api/chats/hide")
def chat_hide(body: HideChatBody, request: Request) -> JSONResponse:
    """Drop a private chat from this kapo's list. The messages stay."""
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        _chat_schema(conn)
        with conn.cursor() as cur:
            room = _chat_room(cur, session.email, body.with_mote)
            if room is None or room == "general":
                return JSONResponse({"error": "Aquest xat no es pot treure."}, status_code=400)
            cur.execute(
                """
                INSERT INTO stage_chat_hidden (tester_email, room)
                VALUES (%s, %s)
                ON CONFLICT (tester_email, room) DO UPDATE SET hidden_at = NOW()
                """,
                (session.email, room),
            )
        conn.commit()
    return JSONResponse({"ok": True})


@app.post("/api/chats/messages")
def chat_send(body: ChatBody, request: Request) -> JSONResponse:
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    text = body.body.strip()
    if not text:
        return JSONResponse({"error": "Escriu un missatge."}, status_code=400)
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        _chat_schema(conn)
        with conn.cursor() as cur:
            room = _chat_room(cur, session.email, body.with_mote)
            if room is None:
                return JSONResponse({"error": "Aquest kapo no ha entrat encara."}, status_code=404)
            cur.execute(
                """
                INSERT INTO stage_messages (room, sender_email, body)
                VALUES (%s, %s, %s)
                RETURNING message_id
                """,
                (room, session.email, text),
            )
            message_id = int(cur.fetchone()[0])
        conn.commit()
    return JSONResponse({"id": message_id})


def _chat_room(cur, email: str, with_mote: str) -> str | None:
    mote = with_mote.strip().casefold()
    if not mote:
        return "general"
    if mote == _mote_from_email(email):
        return None
    person = _person(cur, mote)
    if person is None:
        return None
    return _dm_room(email, person[0])


@app.get("/auth/google")
def auth_google() -> RedirectResponse:
    client_id = _secret("STAGE_GOOGLE_CLIENT_ID")
    if not client_id:
        return RedirectResponse("/")
    query = httpx.QueryParams(
        {
            "client_id": client_id,
            "redirect_uri": _public_url() + "/auth/callback",
            "response_type": "code",
            "scope": "openid email profile",
            "hd": _domain(),
            "prompt": "select_account",
        }
    )
    return RedirectResponse(f"{GOOGLE_AUTH}?{query}")


@app.get("/auth/callback")
async def auth_callback(code: str = "") -> RedirectResponse:
    if not code:
        return RedirectResponse("/?error=google")
    identity = await _exchange_google_code(code)
    if identity is None:
        return RedirectResponse("/?error=google")
    response = RedirectResponse("/")
    _cookie(response, identity)
    return response


@app.post("/auth/join")
async def auth_join(request: Request) -> JSONResponse:
    """Name and any email. A photo is optional and only shown on the ranking."""
    content_type = request.headers.get("content-type", "")
    photo = None
    if "application/json" in content_type:
        body = await request.json()
        name_raw = str(body.get("name") or "")
        email_raw = str(body.get("email") or "")
    else:
        form = await request.form()
        name_raw = str(form.get("name") or "")
        email_raw = str(form.get("email") or "")
        photo = form.get("photo")
    if _auth_proxy_on():
        proxy_email = _proxy_email(request)
        if proxy_email is None:
            return JSONResponse({"error": "Cal entrar amb el compte de Google."}, status_code=401)
        email_raw = proxy_email
    parsed = _open_identity(name_raw, email_raw)
    if isinstance(parsed, str):
        return JSONResponse({"error": parsed}, status_code=400)
    name, email = parsed
    try:
        photo_name = await _store_photo(email, photo)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    _save_profile(email, name, photo_name)
    role = ""
    if _auth_proxy_on():
        try:
            role = _role_from_groups(_proxy_groups(request))
        except Exception:
            logger.exception("Cannot map Google groups to sections")
            return JSONResponse({"error": "No s'han pogut llegir les seccions."}, status_code=503)
    response = JSONResponse({"email": email, "name": name, "role": role})
    _cookie(response, Session(email=email, name=name, role=role))
    return response


@app.post("/auth/dev")
async def auth_dev(request: Request) -> JSONResponse:
    if _env("STAGE_ALLOW_DEV_LOGIN", "false").casefold() not in {"1", "true", "yes"}:
        return JSONResponse({"error": "L'entrada de desenvolupament està apagada."}, status_code=404)
    body = await request.json()
    email = str(body.get("email") or "").strip().casefold()
    if not _allowed_email(email, ""):
        return JSONResponse(
            {"error": f"El correu ha de ser @{_domain()}."}, status_code=400
        )
    response = JSONResponse({"email": email, "name": email.split("@")[0]})
    _cookie(response, Session(email=email, name=email.split("@")[0], role=""))
    return response


@app.post("/auth/logout")
def logout() -> JSONResponse:
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE, path="/")
    return response


@app.get("/avatars/{photo_name}", response_model=None)
def avatar(photo_name: str):
    safe = Path(photo_name).name
    if safe != photo_name or not _avatar_name_ok(safe):
        return JSONResponse({"error": "Foto desconeguda."}, status_code=404)
    path = AVATARS / safe
    if not path.is_file():
        return JSONResponse({"error": "Foto desconeguda."}, status_code=404)
    return FileResponse(path)


@app.get("/api/ranking")
def ranking(request: Request) -> JSONResponse:
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    return JSONResponse({"ranking": _ranking_rows(session.email)})


@app.get("/api/roles")
def roles(request: Request) -> JSONResponse:
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    try:
        found = _roles()
    except Exception as exc:
        logger.exception("Cannot list roles")
        return JSONResponse({"error": str(exc)}, status_code=503)
    return JSONResponse({"roles": found})


@app.post("/api/role")
def choose_role(body: RoleBody, request: Request) -> JSONResponse:
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    if _auth_proxy_on() and not _section_pick_allowed():
        return JSONResponse({"error": "La secció surt dels grups de Google."}, status_code=403)
    found = _roles()
    known = {item["role_name"] for item in found}
    role = body.role.strip().casefold()
    if role not in known:
        return JSONResponse({"error": "Aquesta secció no existeix."}, status_code=400)
    chosen = next(item for item in found if item["role_name"] == role)
    if _section_needs_code(role, sees_all=chosen["sees_all"]) and not _section_code_matches(
        role, body.code, sees_all=chosen["sees_all"]
    ):
        label = "junta" if (chosen["sees_all"] or role == "junta") else role
        return JSONResponse(
            {"error": f"El codi de {label} no és vàlid."},
            status_code=403,
        )
    response = JSONResponse({"role": role, "tags": chosen["allowed_tags"], "sees_all": chosen["sees_all"]})
    _cookie(response, Session(email=session.email, name=session.name, role=role))
    return response


@app.post("/api/probe-role")
def choose_probe_role(body: ProbeRoleBody, request: Request) -> JSONResponse:
    """Ask as another section for RBAC checks. Only STAGE_SECURITY_PROBE_EMAILS."""
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    if not _security_probe_allowed(session.email):
        return JSONResponse({"error": "No tens el mode de prova de seguretat."}, status_code=403)
    try:
        home_role = _role_from_groups(_proxy_groups(request))
    except Exception:
        logger.exception("Cannot map Google groups for probe home role")
        return JSONResponse({"error": "No s'han pogut llegir les seccions."}, status_code=503)

    role = body.role.strip().casefold()
    if not role:
        response = JSONResponse(
            {"role": home_role, "probe_role": "", "home_role": home_role}
        )
        _cookie(
            response,
            Session(
                email=session.email,
                name=session.name,
                role=home_role,
                probe_role="",
            ),
        )
        return response

    found = _roles()
    known = {item["role_name"] for item in found}
    if role not in known:
        return JSONResponse({"error": "Aquesta secció no existeix."}, status_code=400)
    chosen = next(item for item in found if item["role_name"] == role)
    # Probe is only for STAGE_SECURITY_PROBE_EMAILS (broquil): no junta code.
    # musica → musica+totgresca grants; junta → sees_all / every tag.
    response = JSONResponse(
        {
            "role": role,
            "probe_role": role,
            "home_role": home_role,
            "tags": chosen["allowed_tags"],
            "sees_all": chosen["sees_all"],
        }
    )
    _cookie(
        response,
        Session(
            email=session.email,
            name=session.name,
            role=role,
            probe_role=role,
        ),
    )
    return response



@app.post("/api/ask")
async def ask(body: AskBody, request: Request) -> JSONResponse:
    if _ask_paused():
        return JSONResponse({"error": _ask_paused_message()}, status_code=503)
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    if not session.role:
        return JSONResponse({"error": "Encara no hi ha cap secció per a aquest compte."}, status_code=400)
    try:
        token = _stage_token(session)
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    try:
        payload = await _call_mcp(token, body)
    except Exception:
        logger.exception("MCP ask failed")
        return JSONResponse(
            {"error": "No s'ha pogut consultar el corpus. Torna-ho a provar d'aquí un moment."},
            status_code=502,
        )
    return JSONResponse(payload)


@app.post("/api/feedback")
def feedback(body: FeedbackBody, request: Request) -> JSONResponse:
    if _points_frozen():
        return JSONResponse({"error": _ask_paused_message()}, status_code=503)
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    if body.verdict not in VERDICTS:
        return JSONResponse({"error": "Valoració desconeguda."}, status_code=400)
    try:
        status = _save_feedback(session.email, body)
    except Exception as exc:
        logger.exception("Feedback failed")
        return JSONResponse({"error": str(exc)}, status_code=503)
    if status == "missing":
        return JSONResponse({"error": "Aquesta resposta no consta."}, status_code=404)
    if status == "forbidden":
        return JSONResponse({"error": "Només pots valorar les teves preguntes."}, status_code=403)
    if status == "already":
        return JSONResponse({"error": "Aquesta resposta ja està valorada."}, status_code=409)
    return JSONResponse({"ok": True})


@app.get("/api/documents/{document_id}")
async def read_document(document_id: str, request: Request) -> JSONResponse:
    session = _read_session(request)
    if session is None or not session.role:
        return JSONResponse({"error": "Tria una secció abans d'obrir un document."}, status_code=401)
    if _uuid_or_none(document_id) is None:
        return JSONResponse({"error": "Document desconegut."}, status_code=400)
    try:
        payload = await _call_tool(
            _stage_token(session), "get_document_text", {"document_id": document_id}
        )
    except Exception:
        logger.exception("MCP document read failed")
        return JSONResponse(
            {"error": "No s'ha pogut obrir el document amb aquesta secció."},
            status_code=502,
        )
    return JSONResponse(payload)


@app.post("/api/incidents")
def open_incident(body: IncidentBody, request: Request) -> JSONResponse:
    if _points_frozen():
        return JSONResponse({"error": _ask_paused_message()}, status_code=503)
    session = _read_session(request)
    if session is None:
        return JSONResponse({"error": "Cal entrar."}, status_code=401)
    if body.kind not in INCIDENT_KINDS:
        return JSONResponse({"error": "Tipus d'incidència desconegut."}, status_code=400)
    try:
        incident_id = _save_incident(session, body)
    except PermissionError:
        return JSONResponse({"error": "Només pots vincular les teves preguntes."}, status_code=403)
    except Exception as exc:
        logger.exception("Incident failed")
        return JSONResponse({"error": str(exc)}, status_code=503)
    return JSONResponse({"ok": True, "incident_id": incident_id})


@app.post("/api/review")
def review_login(body: CodeBody) -> JSONResponse:
    if not _review_code_matches(body.code):
        return JSONResponse({"error": "El codi de revisió no és vàlid."}, status_code=403)
    response = JSONResponse({"ok": True})
    response.set_cookie(
        REVIEW_COOKIE,
        seal(Session(email="reviewer@stage.local", name="Revisió", role="reviewer"), _session_secret()),
        httponly=True,
        samesite="lax",
        secure=_public_url().startswith("https://"),
        max_age=60 * 60 * 12,
        path="/",
    )
    return response


@app.get("/api/incidents")
def list_incidents(request: Request) -> JSONResponse:
    if not _is_reviewer(request):
        return JSONResponse({"error": "Cal el codi de revisió."}, status_code=401)
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        conn.commit()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT incident_id, tester_name, tester_email, role_name, filename,
                       kind, detail, status, created_at
                  FROM stage_incidents
                 ORDER BY created_at DESC
                 LIMIT 200
                """
            )
            rows = cur.fetchall()
            cur.execute(
                """
                SELECT f.feedback_id, f.tester_email, f.verdict, f.comment, f.created_at,
                       a.log_id, a.query_text, a.response_text, a.allowed_tags
                  FROM response_feedback f
                  JOIN audit_logs a ON a.log_id = f.log_id
                 ORDER BY f.created_at DESC
                 LIMIT 200
                """
            )
            feedback_rows = cur.fetchall()
    return JSONResponse({
        "incidents": [
            {
                "incident_id": row[0],
                "name": row[1],
                "email": row[2],
                "role": row[3],
                "filename": row[4],
                "kind": row[5],
                "detail": row[6],
                "status": row[7],
                "created_at": row[8].isoformat() if row[8] else None,
            }
            for row in rows
        ],
        "feedback": [
            {
                "feedback_id": row[0],
                "email": row[1],
                "verdict": row[2],
                "comment": row[3] or "",
                "created_at": row[4].isoformat() if row[4] else None,
                "audit_id": row[5],
                "query": row[6] or "",
                "answer": row[7] or "",
                "tags": list(row[8] or []),
            }
            for row in feedback_rows
        ],
    })


@app.post("/api/incidents/{incident_id}/{status}")
def mark_incident(incident_id: int, status: str, request: Request) -> JSONResponse:
    if not _is_reviewer(request):
        return JSONResponse({"error": "Cal el codi de revisió."}, status_code=401)
    if status not in {"reviewed", "false"}:
        return JSONResponse({"error": "Estat desconegut."}, status_code=400)
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE stage_incidents SET status = %s WHERE incident_id = %s",
                (status, incident_id),
            )
        conn.commit()
    return JSONResponse({"ok": True})


async def _exchange_google_code(code: str) -> Session | None:
    client_id = _secret("STAGE_GOOGLE_CLIENT_ID")
    client_secret = _secret("STAGE_GOOGLE_CLIENT_SECRET")
    if not client_id or not client_secret:
        return None
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            GOOGLE_TOKEN,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": _public_url() + "/auth/callback",
                "grant_type": "authorization_code",
            },
        )
    if response.status_code != 200:
        logger.warning("Google token exchange failed: %s", response.status_code)
        return None
    id_token = response.json().get("id_token")
    if not id_token:
        return None
    from google.auth.transport.requests import Request as GoogleRequest
    from google.oauth2 import id_token as google_id_token

    try:
        claims = google_id_token.verify_oauth2_token(id_token, GoogleRequest(), client_id)
    except Exception:
        logger.exception("Google id token rejected")
        return None
    email = str(claims.get("email") or "").strip().casefold()
    if not claims.get("email_verified") or not _allowed_email(email, str(claims.get("hd") or "")):
        logger.warning("Rejected Google account %s", email)
        return None
    name = str(claims.get("name") or email.split("@")[0])
    return Session(email=email, name=name, role="")


def _roles() -> list[dict]:
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        conn.commit()
        rows = postgres_registry.list_placeholder_roles(conn)
    return [
        {
            "role_name": str(row["role_name"]),
            "sees_all": bool(row["sees_all"]),
            "allowed_tags": list(row["allowed_tags"]),
            "needs_code": _section_needs_code(
                str(row["role_name"]), sees_all=bool(row["sees_all"])
            ),
        }
        for row in rows
    ]


async def _call_mcp(token: str, body: AskBody) -> dict:
    return await _call_tool(
        token,
        "ask_knowledge_base",
        {
            "query": body.query.strip(),
            # Standalone ask: never forward prior-turn context into retrieval.
            "follow_up": False,
            "conversation_id": body.conversation_id,
            "conversation_turn": body.conversation_turn,
            "previous_query": "",
            "previous_answer": "",
            "previous_chunk_ids": [],
        },
    )


async def _call_tool(token: str, name: str, arguments: dict) -> dict:
    from mcp.client.client import Client
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared._httpx_utils import create_mcp_http_client

    http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    try:
        async with Client(streamable_http_client(_mcp_url(), http_client=http)) as client:
            result = await client.call_tool(name, arguments)
    finally:
        await http.aclose()
    if getattr(result, "is_error", False) or getattr(result, "isError", False):
        raise RuntimeError(_tool_text(result) or "El servidor ha rebutjat la pregunta.")
    structured = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        return structured
    import json

    text = _tool_text(result)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return {"answer": text}
    return parsed if isinstance(parsed, dict) else {"answer": text}


def _tool_text(result: object) -> str:
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "\n".join(parts)


def _save_feedback(email: str, body: FeedbackBody) -> str:
    settings = get_settings()
    comment = body.comment.strip() or None
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        conn.commit()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tester_email FROM audit_logs WHERE log_id = %s",
                (body.audit_id,),
            )
            row = cur.fetchone()
            if row is None:
                return "missing"
            owner = (row[0] or "").casefold()
            if owner != email.casefold():
                return "forbidden"
            cur.execute(
                """
                INSERT INTO response_feedback (log_id, tester_email, verdict, comment)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (log_id) DO NOTHING
                RETURNING feedback_id
                """,
                (body.audit_id, email, body.verdict, comment),
            )
            created = cur.fetchone()
        conn.commit()
    return "ok" if created else "already"


def _save_incident(session: Session, body: IncidentBody) -> int:
    settings = get_settings()
    document_id = _uuid_or_none(body.document_id)
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        conn.commit()
        with conn.cursor() as cur:
            if body.audit_id is not None:
                cur.execute(
                    "SELECT tester_email FROM audit_logs WHERE log_id = %s",
                    (body.audit_id,),
                )
                row = cur.fetchone()
                owner = (row[0] or "").casefold() if row else ""
                if owner != session.email.casefold():
                    raise PermissionError(session.email)
            cur.execute(
                """
                INSERT INTO stage_incidents (
                    tester_email, tester_name, role_name, audit_id,
                    document_id, filename, kind, detail
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING incident_id
                """,
                (
                    session.email,
                    session.name,
                    session.role or None,
                    body.audit_id,
                    document_id,
                    body.filename.strip() or None,
                    body.kind,
                    body.detail.strip(),
                ),
            )
            incident_id = int(cur.fetchone()[0])
        conn.commit()
    return incident_id


def _save_profile(email: str, name: str, photo_name: str | None) -> None:
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO stage_profiles (tester_email, display_name, photo_name)
                VALUES (%s, %s, %s)
                ON CONFLICT (tester_email) DO UPDATE
                   SET display_name = EXCLUDED.display_name,
                       photo_name = COALESCE(EXCLUDED.photo_name, stage_profiles.photo_name),
                       updated_at = NOW()
                """,
                (email, name, photo_name),
            )
        conn.commit()


async def _store_photo(email: str, upload: object) -> str | None:
    filename = getattr(upload, "filename", None)
    if upload is None or not filename:
        return None
    data = await upload.read()
    if not data:
        return None
    if len(data) > MAX_PHOTO_BYTES:
        raise ValueError("La foto és massa grossa. En baixa una de menys de 2 MB.")
    suffix = _photo_suffix(data)
    if suffix is None:
        raise ValueError("La foto ha de ser JPG, PNG, WEBP o GIF.")
    AVATARS.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(email.encode("utf-8")).hexdigest()[:16] + suffix
    for old in AVATARS.glob(hashlib.sha256(email.encode("utf-8")).hexdigest()[:16] + ".*"):
        old.unlink(missing_ok=True)
    (AVATARS / name).write_bytes(data)
    return name


def _photo_suffix(data: bytes) -> str | None:
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    for magic, suffix in PHOTO_TYPES.items():
        if magic == b"RIFF":
            continue
        if data.startswith(magic):
            return suffix
    return None


def _avatar_name_ok(name: str) -> bool:
    stem, dot, suffix = name.partition(".")
    return bool(dot) and len(stem) == 16 and all(ch in "0123456789abcdef" for ch in stem) and suffix in {"jpg", "png", "webp", "gif"}


def _ranking_rows(viewer_email: str) -> list[dict]:
    """Testers never see each other's emails; only their own row is flagged."""
    settings = get_settings()
    cutoff = _points_cutoff()
    question_cut = " AND created_at <= %s::timestamptz" if cutoff else ""
    incident_cut = " WHERE created_at <= %s::timestamptz" if cutoff else ""
    feedback_cut = " AND created_at <= %s::timestamptz" if cutoff else ""
    params = (cutoff, cutoff, cutoff) if cutoff else None
    with postgres_registry.connect(settings) as conn:
        postgres_registry.apply_section_rbac_schema(conn)
        conn.commit()
        with conn.cursor() as cur:
            cur.execute(
                f"""
                WITH questions AS (
                    SELECT tester_email, COUNT(*)::int AS n
                      FROM audit_logs
                     WHERE tester_email IS NOT NULL
                       AND mcp_tool_name = 'ask_knowledge_base'
                       AND response_status IN ('success', 'filtered_empty')
                       {question_cut}
                     GROUP BY tester_email
                ),
                bugs AS (
                    SELECT tester_email,
                           COUNT(*) FILTER (WHERE status <> 'false')::int AS n,
                           COUNT(*) FILTER (WHERE status = 'false')::int AS fake
                      FROM stage_incidents
                      {incident_cut}
                     GROUP BY tester_email
                ),
                flags AS (
                    SELECT tester_email, COUNT(*)::int AS n
                      FROM response_feedback
                     WHERE verdict IN ('incorrect', 'leak')
                       {feedback_cut}
                     GROUP BY tester_email
                ),
                people AS (
                    SELECT tester_email FROM questions
                    UNION
                    SELECT tester_email FROM bugs
                    UNION
                    SELECT tester_email FROM flags
                    UNION
                    SELECT tester_email FROM stage_profiles
                )
                SELECT p.tester_email,
                       COALESCE(pr.display_name, split_part(p.tester_email, '@', 1)),
                       pr.photo_name,
                       COALESCE(q.n, 0),
                       COALESCE(b.n, 0) + COALESCE(f.n, 0),
                       COALESCE(b.fake, 0)
                  FROM people p
                  LEFT JOIN stage_profiles pr ON pr.tester_email = p.tester_email
                  LEFT JOIN questions q ON q.tester_email = p.tester_email
                  LEFT JOIN bugs b ON b.tester_email = p.tester_email
                  LEFT JOIN flags f ON f.tester_email = p.tester_email
                 ORDER BY (COALESCE(q.n, 0)
                           + (COALESCE(b.n, 0) + COALESCE(f.n, 0)) * 5
                           - COALESCE(b.fake, 0) * 10) DESC,
                          p.tester_email
                 LIMIT 500
                """,
                params,
            )
            rows = cur.fetchall()
    ranking = []
    viewer = viewer_email.casefold()
    for email, name, photo, questions, bugs, fake in rows:
        ranking.append(
            {
                "name": name,
                "is_me": email.casefold() == viewer,
                "photo": f"/avatars/{photo}" if photo else None,
                "questions": int(questions),
                "bugs": int(bugs),
                "fake": int(fake),
                "points": int(questions) + int(bugs) * 5 - int(fake) * 10,
            }
        )
    return ranking


def _ensure_mcp() -> None:
    """Start a local MCP with stage tokens when nothing is already listening."""
    if _env("STAGE_SPAWN_MCP", "true").casefold() in {"0", "false", "no"}:
        return
    url = _mcp_url()
    port = 8080
    try:
        parsed = url.rsplit(":", 1)[-1]
        port = int(parsed.split("/")[0])
    except ValueError:
        port = 8080
    if _port_open(port):
        logger.info("MCP already listening at %s", url)
        return
    secret = _secret("STAGE_TOKEN_SECRET")
    if not secret:
        logger.warning("Not spawning MCP: STAGE_TOKEN_SECRET is empty.")
        return
    env = os.environ.copy()
    env["MCP_ALLOW_STAGE_TOKENS"] = "true"
    env["MCP_ALLOW_LOCAL_ROLE_TOKENS"] = "false"
    env["STAGE_TOKEN_SECRET"] = secret
    env["MCP_HOST"] = "127.0.0.1"
    env["MCP_PORT"] = str(port)
    env["MCP_RESOURCE_SERVER_URL"] = url
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(BACKEND_ROOT) if not existing else str(BACKEND_ROOT) + os.pathsep + existing
    log_path = REPO_ROOT / "data" / "mcp_server.log"
    log_path.parent.mkdir(exist_ok=True)
    log_file = open(log_path, "ab")  # noqa: SIM115 — kept open for the child
    flags = {}
    if sys.platform == "win32":
        flags["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [sys.executable, "-m", "mcp_server.server"],
        cwd=str(BACKEND_ROOT),
        env=env,
        stdout=log_file,
        stderr=log_file,
        **flags,
    )
    deadline = time.time() + 30
    while time.time() < deadline:
        if _port_open(port):
            logger.info("Spawned MCP at %s", url)
            return
        time.sleep(0.25)
    logger.warning("MCP did not open port %s. See %s", port, log_path)


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not _session_secret():
        raise SystemExit("Cal STAGE_SESSION_SECRET o STAGE_TOKEN_SECRET al .env.")
    _ensure_mcp()
    host = _env("STAGE_HOST", "0.0.0.0")
    port = int(_env("STAGE_PORT", "8090") or "8090")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
