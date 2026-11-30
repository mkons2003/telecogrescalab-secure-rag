"""Stage tokens, the tester session, and who is allowed to log in."""

from __future__ import annotations

from mcp_server.auth.stage_tokens import read_stage_token, sign_stage_token
from stage.groups import sections_from_groups
from stage.server import (
    VERDICTS,
    _allowed_email,
    _copy_text,
    _dm_partner,
    _dm_room,
    _email_from_proxy,
    _junta_code_matches,
    _mote_from_email,
    _open_identity,
)
from stage.session import Session, seal, unseal

SECRET = "stage-test-secret"
AUDIENCE = "http://127.0.0.1:8082/mcp"


def test_stage_token_roundtrip():
    token = sign_stage_token(
        secret=SECRET,
        role="Catering",
        tester_email="Marti@Telecogresca.com",
        audience=AUDIENCE,
        now=1_700_000_000,
    )
    payload = read_stage_token(token, secret=SECRET, audience=AUDIENCE, now=1_700_000_010)
    assert payload is not None
    assert payload["sub"] == "role:catering"
    assert payload["tester"] == "marti@telecogresca.com"


def test_stage_token_rejects_other_audience_and_expiry():
    token = sign_stage_token(
        secret=SECRET,
        role="junta",
        tester_email="a@telecogresca.com",
        audience=AUDIENCE,
        now=1_700_000_000,
    )
    assert read_stage_token(token, secret=SECRET, audience="http://other/mcp", now=1_700_000_010) is None
    assert read_stage_token(token, secret="other", audience=AUDIENCE, now=1_700_000_010) is None
    assert read_stage_token(token, secret=SECRET, audience=AUDIENCE, now=1_700_000_000 + 121) is None
    assert read_stage_token("role:junta", secret=SECRET, audience=AUDIENCE) is None


def test_session_cookie_keeps_the_chosen_role():
    raw = seal(Session(email="A@telecogresca.com", name="Ada", role="junta"), SECRET, now=1_700_000_000)
    session = unseal(raw, SECRET, now=1_700_000_100)
    assert session == Session(email="a@telecogresca.com", name="Ada", role="junta")
    assert unseal(raw, "no", now=1_700_000_100) is None
    assert unseal(raw + "x", SECRET, now=1_700_000_100) is None


def test_session_cookie_keeps_probe_role():
    raw = seal(
        Session(email="broquil@telecogresca.com", name="broquil", role="bar", probe_role="bar"),
        SECRET,
        now=1_700_000_000,
    )
    session = unseal(raw, SECRET, now=1_700_000_100)
    assert session.probe_role == "bar"
    assert session.role == "bar"


def test_login_is_limited_to_the_association_domain(monkeypatch):
    monkeypatch.setenv("STAGE_ALLOWED_DOMAIN", "telecogresca.com")
    assert _allowed_email("ada@telecogresca.com", "telecogresca.com")
    assert _allowed_email("ada@telecogresca.com", "")
    assert not _allowed_email("ada@gmail.com", "")
    assert not _allowed_email("ada@telecogresca.com", "gmail.com")


def test_private_room_is_the_same_for_both_kapos():
    room = _dm_room("Broquil@telecogresca.com", "ada@telecogresca.com")
    assert room == _dm_room("ada@telecogresca.com", "broquil@telecogresca.com")
    assert _dm_partner(room, "broquil@telecogresca.com") == "ada@telecogresca.com"
    assert _dm_partner(room, "fora@telecogresca.com") is None
    assert _copy_text("  /copia això  ") == "copia això"
    assert _copy_text("hola") is None


def test_mote_is_the_whole_mailbox():
    assert _mote_from_email("broquil@telecogresca.com") == "broquil"
    assert _mote_from_email("Nom.Cognom@Telecogresca.com") == "nom.cognom"
    try:
        _mote_from_email("@telecogresca.com")
    except ValueError:
        return
    raise AssertionError("empty mailbox")


def test_open_login_accepts_any_domain():
    assert _open_identity("Ada", "ada@gmail.com") == ("Ada", "ada@gmail.com")
    assert _open_identity("  Jo  ", "Jo@Telecogresca.com") == ("Jo", "jo@telecogresca.com")
    assert _open_identity("A", "ada@gmail.com") == "Escriu el teu mote."
    assert _open_identity("Ada", "ada") == "Escriu un correu vàlid."


def test_proxy_email_stays_off_until_oauth2_proxy_is_the_only_door(monkeypatch):
    monkeypatch.setenv("STAGE_ALLOWED_DOMAIN", "telecogresca.com")
    monkeypatch.setenv("STAGE_AUTH_PROXY", "false")
    assert _email_from_proxy("ada@telecogresca.com") is None
    monkeypatch.setenv("STAGE_AUTH_PROXY", "true")
    assert _email_from_proxy("Ada@Telecogresca.com") == "ada@telecogresca.com"
    assert _email_from_proxy("ada@gmail.com") is None
    assert _email_from_proxy("") is None


def test_google_groups_become_one_role_plus_totgresca():
    roles = [("catering", False), ("cultura", False), ("junta", True), ("totgresca", False), ("restricted", False)]
    assert sections_from_groups(["cultura@telecogresca.com"], roles) == "cultura"
    assert sections_from_groups(["seccio-cultura@telecogresca.com", "Catering"], roles) == "catering+cultura"
    assert sections_from_groups(["junta@telecogresca.com", "cultura@telecogresca.com"], roles) == "junta"
    assert sections_from_groups(["amics@telecogresca.com"], roles) == "totgresca"
    assert sections_from_groups([], roles) == "totgresca"


def test_long_drive_group_names_map_to_short_roles():
    roles = [("instalacio", False), ("seguretat", False), ("junta", True)]
    assert sections_from_groups(["INSTAL·LACIÓ@telecogresca.com"], roles) == "instalacio"
    assert sections_from_groups(["seguretat-i-logistica@telecogresca.com"], roles) == "seguretat"


def test_junta_code_is_required_and_exact(monkeypatch):
    monkeypatch.setenv("STAGE_JUNTA_CODE", "gresca-secret")
    assert _junta_code_matches("gresca-secret")
    assert _junta_code_matches("  gresca-secret  ")
    assert not _junta_code_matches("Gresca-secret")
    assert not _junta_code_matches("altre")
    assert not _junta_code_matches("")
    monkeypatch.setenv("STAGE_JUNTA_CODE", "")
    assert not _junta_code_matches("gresca-secret")


def test_feedback_verdicts_are_the_agreed_set():
    assert VERDICTS == ("correct", "incorrect", "incomplete", "unknown", "leak")
