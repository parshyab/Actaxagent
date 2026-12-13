"""Step 6 checks: webhook verification handshake, signature rejection, Meta
payload parsing, and process restart mid-survey losing nothing."""

import hashlib
import hmac
import json
import os

os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "verify-tok")
os.environ.setdefault("WHATSAPP_APP_SECRET", "app-secret")

from fastapi.testclient import TestClient  # noqa: E402

import app  # noqa: E402
import whatsapp  # noqa: E402
from store import Store  # noqa: E402

client = TestClient(app.app)


# ---- verification handshake (GET) ----------------------------------------- #
def test_verify_handshake_returns_challenge():
    r = client.get("/webhook", params={
        "hub.mode": "subscribe",
        "hub.verify_token": "verify-tok",
        "hub.challenge": "challenge-123",
    })
    assert r.status_code == 200
    assert r.text == "challenge-123"


def test_verify_handshake_wrong_token_rejected():
    r = client.get("/webhook", params={
        "hub.mode": "subscribe",
        "hub.verify_token": "wrong",
        "hub.challenge": "x",
    })
    assert r.status_code == 403


# ---- signature ------------------------------------------------------------ #
def test_signature_valid_and_invalid():
    body = b'{"hello":"world"}'
    good = "sha256=" + hmac.new(b"app-secret", body, hashlib.sha256).hexdigest()
    assert whatsapp.verify_signature("app-secret", body, good) is True
    assert whatsapp.verify_signature("app-secret", body, "sha256=deadbeef") is False
    assert whatsapp.verify_signature("app-secret", body, None) is False


def test_post_bad_signature_rejected():
    r = client.post("/webhook", content=b"{}",
                    headers={"X-Hub-Signature-256": "sha256=bad"})
    assert r.status_code == 403


# ---- payload parsing ------------------------------------------------------ #
def _wrap(message: dict) -> dict:
    return {"entry": [{"changes": [{"value": {"messages": [message]}}]}]}


def test_parse_text():
    frm, inc = whatsapp.parse_incoming(_wrap(
        {"from": "9199", "type": "text", "text": {"body": "hello"}}))
    assert frm == "9199" and inc == "hello"


def test_parse_button_reply():
    frm, inc = whatsapp.parse_incoming(_wrap(
        {"from": "9199", "type": "interactive",
         "interactive": {"type": "button_reply", "button_reply": {"id": "yes", "title": "Yes"}}}))
    assert inc == "yes"


def test_parse_list_reply():
    frm, inc = whatsapp.parse_incoming(_wrap(
        {"from": "9199", "type": "interactive",
         "interactive": {"type": "list_reply", "list_reply": {"id": "25_34", "title": "25-34"}}}))
    assert inc == "25_34"


def test_parse_audio():
    frm, inc = whatsapp.parse_incoming(_wrap(
        {"from": "9199", "type": "audio", "audio": {"id": "MEDIA42"}}))
    assert inc == {"audio": "MEDIA42"}


def test_parse_status_callback_is_none():
    assert whatsapp.parse_incoming({"entry": [{"changes": [{"value": {"statuses": []}}]}]}) is None


# ---- outgoing payload shape ----------------------------------------------- #
def test_to_payload_buttons_and_list():
    btn = whatsapp.to_payload(
        {"type": "buttons", "body": "Pick", "options": [{"id": "a", "title": "A"}]}, "9199")
    assert btn["interactive"]["type"] == "button"
    assert btn["interactive"]["action"]["buttons"][0]["reply"]["id"] == "a"

    lst = whatsapp.to_payload(
        {"type": "list", "body": "Pick", "list_button": "Choose",
         "options": [{"id": "a", "title": "A"}]}, "9199")
    assert lst["interactive"]["type"] == "list"
    assert lst["interactive"]["action"]["sections"][0]["rows"][0]["id"] == "a"


# ---- process_incoming: restart mid-survey loses nothing ------------------- #
def test_process_and_resume_across_restart(script, tmp_path):
    db = os.path.join(tmp_path, "s.db")
    phone = "919812345678"

    store = Store(f"sqlite:///{db}")
    app.process_incoming(store, script, phone, "yes", now=10, client=None)  # reply to C0
    s1 = store.load_by_phone(phone)
    assert s1["current"] == "C1"
    store.close()

    # simulate a process restart: brand-new Store on the same file
    store2 = Store(f"sqlite:///{db}")
    app.process_incoming(store2, script, phone, "en", now=11, client=None)  # answer C1
    s2 = store2.load_by_phone(phone)
    assert s2["current"] == "C2"
    assert s2["answers"]["invite_response"] == "yes"   # earlier answer retained
    assert s2["language"] == "en"
    store2.close()


def test_stop_opts_out_and_silences(script, tmp_path):
    store = Store(f"sqlite:///{os.path.join(tmp_path, 's.db')}")
    phone = "919800000000"
    app.process_incoming(store, script, phone, "yes", now=1, client=None)
    app.process_incoming(store, script, phone, "STOP", now=2, client=None)
    assert store.is_opted_out(phone) is True
    out = app.process_incoming(store, script, phone, "hello again", now=3, client=None)
    assert out == []           # no further messages once opted out
    store.close()


def test_delete_erases_respondent(script, tmp_path):
    store = Store(f"sqlite:///{os.path.join(tmp_path, 's.db')}")
    phone = "919700000000"
    app.process_incoming(store, script, phone, "yes", now=1, client=None)
    app.process_incoming(store, script, phone, "DELETE", now=2, client=None)
    assert store.load_by_phone(phone) is None     # answers gone
    assert store.is_opted_out(phone) is True       # and no more messages
    store.close()
