"""Ask authorized questions through the MCP server, as a chosen section role.

This is the local RBAC path. `test_search.py` is operator-only and ignores tags.
Until Keycloak is running, the MCP process accepts `Authorization: Bearer
role:<section>` when `MCP_ALLOW_LOCAL_ROLE_TOKENS` is true (this script turns
that flag on for the child it starts).

    python backend/scripts/ask.py
    python backend/scripts/ask.py --list-roles
    python backend/scripts/ask.py --role catering
    python backend/scripts/ask.py --role junta "Què es va acordar a totgresca?"

Interactive turns after the first are follow-ups in the same thread (`/nou`
starts a new one). Changing `/rol` also resets the thread so chunks cannot
cross a grant boundary.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

from config.settings import get_settings  # noqa: E402
from ingestion.loading import postgres_registry  # noqa: E402
from mcp_server.auth.local_roles import parse_local_role_token  # noqa: E402
from mcp_server.config import MCPSettings  # noqa: E402

_COMMANDS = (
    "/nou  fil nou    /rol  canvia de rol    /tags  etiquetes    /sortir  surt"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--role",
        default="",
        help="Section role to impersonate (junta, catering, …). Prompted if omitted.",
    )
    parser.add_argument(
        "query",
        nargs="*",
        default=None,
        help="One-shot question. Omit for an interactive prompt.",
    )
    parser.add_argument(
        "--list-roles",
        action="store_true",
        help="Print placeholder roles and exit.",
    )
    parser.add_argument(
        "--mcp-url",
        default="",
        help="Existing MCP Streamable HTTP URL. Default: MCP_RESOURCE_SERVER_URL.",
    )
    parser.add_argument(
        "--no-start",
        action="store_true",
        help="Do not spawn the MCP server; fail if nothing is listening.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        roles = _load_roles()
    except Exception as exc:  # noqa: BLE001 - CLI: print connection error and exit
        print(f"No s'han pogut llegir els rols des de PostgreSQL: {exc}", file=sys.stderr)
        return 1
    if not roles:
        print(
            "No hi ha usuaris placeholder (role:<secció>). Torna a carregar el corpus.",
            file=sys.stderr,
        )
        return 1

    if args.list_roles:
        _print_roles(roles)
        return 0

    role = (args.role or "").strip().casefold()
    if not role:
        role = _pick_role(roles)
        if not role:
            return 1
    if role not in {item["role_name"] for item in roles}:
        print(f"Rol desconegut: {role!r}. Rols: {_role_names(roles)}", file=sys.stderr)
        return 1

    mcp_settings = MCPSettings()
    if args.no_start:
        url = (args.mcp_url or mcp_settings.resource_server_url).rstrip("/")
    else:
        url = _ensure_mcp(args.mcp_url, mcp_settings)

    query = " ".join(args.query).strip() if args.query else ""
    return asyncio.run(_session(url, role, roles, query))


@dataclass
class Thread:
    """One chat thread under the current role."""

    conversation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    turn: int = 0
    previous_query: str = ""
    previous_answer: str = ""
    previous_chunk_ids: list[str] = field(default_factory=list)

    def reset(self) -> None:
        self.conversation_id = str(uuid.uuid4())
        self.turn = 0
        self.previous_query = ""
        self.previous_answer = ""
        self.previous_chunk_ids = []

    def remember(self, query: str, payload: dict[str, Any]) -> None:
        self.conversation_id = str(payload.get("conversation_id") or self.conversation_id)
        self.turn = int(payload.get("conversation_turn") or self.turn)
        self.previous_query = query
        self.previous_answer = str(payload.get("answer") or "")
        self.previous_chunk_ids = [
            str(chunk["chunk_id"])
            for chunk in (payload.get("chunks") or [])
            if chunk.get("chunk_id")
        ]


def _load_roles() -> list[dict[str, Any]]:
    settings = get_settings()
    with postgres_registry.connect(settings) as conn:
        rows = postgres_registry.list_placeholder_roles(conn)
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for row in rows:
        name = str(row["role_name"])
        if name in seen:
            continue
        seen.add(name)
        tags = tuple(dict.fromkeys(row["allowed_tags"]))  # type: ignore[arg-type]
        unique.append({**row, "role_name": name, "allowed_tags": tags})
    unique.sort(key=lambda item: (not bool(item["sees_all"]), str(item["role_name"])))
    return unique


def _print_roles(roles: list[dict[str, Any]]) -> None:
    print("Rols placeholder (Bearer role:<nom>):")
    for index, item in enumerate(roles, start=1):
        tags = ", ".join(item["allowed_tags"]) or "(cap)"
        scope = "veu tot" if item["sees_all"] else tags
        print(f"  {index}) {item['role_name']:<16} {scope}")


def _role_names(roles: list[dict[str, Any]]) -> str:
    return ", ".join(item["role_name"] for item in roles)


def _pick_role(roles: list[dict[str, Any]]) -> str:
    if not sys.stdin.isatty():
        print("Cal --role quan l'entrada no és interactiva.", file=sys.stderr)
        return ""
    _print_roles(roles)
    print()
    while True:
        raw = input("Tria un rol (número o nom): ").strip()
        if not raw:
            return ""
        if raw.isdigit():
            index = int(raw)
            if 1 <= index <= len(roles):
                return str(roles[index - 1]["role_name"])
            print(f"Número fora de rang (1–{len(roles)}).")
            continue
        name = raw.casefold()
        if name in {item["role_name"] for item in roles}:
            return name
        print(f"Rol desconegut. Rols: {_role_names(roles)}")


def _ensure_mcp(preferred_url: str, settings: MCPSettings) -> str:
    port = settings.port
    url = (preferred_url or settings.resource_server_url).rstrip("/")
    if _port_open("127.0.0.1", port) and _looks_like_mcp(url):
        print(f"MCP ja escolta a {url}.")
        return url
    if _port_open("127.0.0.1", port):
        existing = _find_running_mcp(8090, 8110)
        if existing:
            print(f"MCP ja escolta a {existing}.")
            return existing
        port = _first_free_port(8090, 8110)
        url = f"http://127.0.0.1:{port}/mcp"
        print(
            f"El port {settings.port} ja el fa servir un altre procés. "
            f"MCP s'engega a {url}."
        )
    _spawn_mcp(url, port)
    return url


def _spawn_mcp(url: str, port: int) -> None:
    env = os.environ.copy()
    env["MCP_ALLOW_LOCAL_ROLE_TOKENS"] = "true"
    env["MCP_HOST"] = "127.0.0.1"
    env["MCP_PORT"] = str(port)
    env["MCP_RESOURCE_SERVER_URL"] = url
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        str(BACKEND_ROOT) if not existing else str(BACKEND_ROOT) + os.pathsep + existing
    )
    log_dir = REPO_ROOT / "data"
    log_dir.mkdir(exist_ok=True)
    log_path = log_dir / "mcp_server.log"
    log_file = open(log_path, "ab")  # noqa: SIM115 — kept open for the child
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [sys.executable, "-m", "mcp_server.server"],
        cwd=str(BACKEND_ROOT),
        env=env,
        stdout=log_file,
        stderr=log_file,
        **kwargs,
    )
    deadline = time.time() + 30
    while time.time() < deadline:
        if _port_open("127.0.0.1", port):
            print(f"MCP engegat a {url} (Bearer role:<secció>).")
            return
        time.sleep(0.25)
    print(
        f"El servidor MCP no ha obert el port {port} en 30 s. Mira {log_path}.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def _looks_like_mcp(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=1.5)
    except urllib.error.HTTPError as exc:
        www = (exc.headers.get("WWW-Authenticate") or "").lower()
        return "oauth-protected-resource" in www or "/mcp" in www
    except OSError:
        return False
    return False


def _find_running_mcp(start: int, stop: int) -> str:
    for port in range(start, stop):
        url = f"http://127.0.0.1:{port}/mcp"
        if _port_open("127.0.0.1", port) and _looks_like_mcp(url):
            return url
    return ""


def _first_free_port(start: int, stop: int) -> int:
    for port in range(start, stop):
        if not _port_open("127.0.0.1", port):
            return port
    raise SystemExit("No hi ha cap port lliure entre 8090 i 8109 per al MCP.")


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


@asynccontextmanager
async def _mcp_client(url: str, role: str):
    from mcp.client.client import Client
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared._httpx_utils import create_mcp_http_client

    subject = parse_local_role_token(f"role:{role}")
    if subject is None:
        raise SystemExit(f"Nom de rol invàlid: {role!r}")
    http = create_mcp_http_client(headers={"Authorization": f"Bearer {subject}"})
    try:
        async with Client(streamable_http_client(url, http_client=http)) as client:
            yield client
    finally:
        await http.aclose()


async def _session(
    url: str, role: str, roles: list[dict[str, Any]], query: str
) -> int:
    thread = Thread()
    if query:
        async with _mcp_client(url, role) as client:
            await _show_grants(client, role)
            await _ask(client, query, thread)
        return 0

    if not sys.stdin.isatty():
        print("Cal una pregunta quan l'entrada no és interactiva.", file=sys.stderr)
        return 1

    current = role
    while True:
        async with _mcp_client(url, current) as client:
            await _show_grants(client, current)
            print(_COMMANDS)
            while True:
                label = f"{current} · torn {thread.turn + 1}"
                try:
                    raw = input(f"\n[{label}] Pregunta: ").strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    return 0
                if not raw or raw in {"/sortir", "/exit", "sortir"}:
                    return 0
                if raw in {"/nou", "/new"}:
                    thread.reset()
                    print("Fil nou: la propera pregunta no porta el context anterior.")
                    continue
                if raw in {"/rol", "/role"}:
                    nxt = _pick_role(roles)
                    if nxt:
                        current = nxt
                        thread.reset()
                        break
                    continue
                if raw in {"/tags"}:
                    await _show_grants(client, current)
                    continue
                await _ask(client, raw, thread)
    return 0


async def _show_grants(client: Any, role: str) -> None:
    payload = await _call(client, "list_accessible_tags", {})
    tags = payload.get("allowed_tags") or []
    sees_all = payload.get("sees_all")
    label = "veu tot" if sees_all else ", ".join(str(tag) for tag in tags) or "(cap)"
    print(f"Rol {payload.get('role') or role}: {label}")


async def _ask(client: Any, query: str, thread: Thread) -> None:
    follow_up = thread.turn > 0
    arguments: dict[str, Any] = {
        "query": query,
        "follow_up": follow_up,
        "conversation_id": thread.conversation_id,
        "conversation_turn": thread.turn + 1,
    }
    if follow_up:
        arguments["previous_query"] = thread.previous_query
        arguments["previous_answer"] = thread.previous_answer
        arguments["previous_chunk_ids"] = thread.previous_chunk_ids
    payload = await _call(client, "ask_knowledge_base", arguments)
    thread.remember(query, payload)
    answer = str(payload.get("answer") or "").strip()
    chunks = payload.get("chunks") or []
    print()
    if payload.get("follow_up"):
        print(f"(seguiment, torn {thread.turn})")
    print(answer or "(sense resposta)")
    if chunks:
        print()
        print("Fonts:")
        seen: set[str] = set()
        for chunk in chunks:
            name = str(chunk.get("filename") or chunk.get("chunk_id") or "")
            tag = str(chunk.get("tag") or "")
            key = f"{name}|{tag}"
            if key in seen:
                continue
            seen.add(key)
            print(f"  - {name}  [{tag}]")


async def _call(client: Any, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await client.call_tool(tool, arguments)
    if getattr(result, "is_error", False) or getattr(result, "isError", False):
        raise SystemExit(_tool_error_text(result))
    structured = getattr(result, "structured_content", None) or getattr(
        result, "structuredContent", None
    )
    if isinstance(structured, dict):
        return structured
    texts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text:
            texts.append(text)
    if not texts:
        return {}
    try:
        parsed = json.loads(texts[0])
    except json.JSONDecodeError:
        return {"text": "\n".join(texts)}
    return parsed if isinstance(parsed, dict) else {"text": texts[0]}


def _tool_error_text(result: Any) -> str:
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "Error MCP: " + (" ".join(parts) or str(result))


if __name__ == "__main__":
    raise SystemExit(main())
