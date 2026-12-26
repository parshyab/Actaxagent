"""FastAPI webhook: GET verifies Meta's handshake, POST receives messages,
runs them through the engine, and sends the replies. Kept thin — all survey
logic lives in engine.py; this file only wires Meta <-> engine <-> store.
"""

from __future__ import annotations

import os
import secrets
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

import config
import engine
import whatsapp
from store import Store

SCRIPT_PATH = os.environ.get("SCRIPT_PATH", os.path.join(os.path.dirname(__file__), "script.yaml"))
_settings = config.get_settings()
MEDIA_DIR = _settings.media_dir


@asynccontextmanager
async def lifespan(app: "FastAPI"):
    # Loud startup check: refuse to run with any required variable missing.
    config.get_settings().require()
    yield


app = FastAPI(title="ACTA WhatsApp Agent", lifespan=lifespan)
_script = engine.load_script(SCRIPT_PATH)


def _new_id() -> str:
    return "r_" + secrets.token_hex(8)


def process_incoming(store: Store, script: dict, wa_phone: str, incoming,
                     now, client: whatsapp.WhatsAppClient | None = None,
                     media_dir: str = MEDIA_DIR) -> list[dict]:
    """Load/create the respondent's session, handle one reply, persist, return
    the messages to send. Pure except for the store and optional media download."""
    if store.is_opted_out(wa_phone):
        return []

    session = store.load_by_phone(wa_phone)
    if session is None:
        session = engine.new_session(script, _new_id(), now)
        store.save_session(session, wa_phone)
        # first inbound is the reply to the invite template (C0); fall through.

    # Voice note: download bytes, log the audio row, hand the engine a path.
    if isinstance(incoming, dict) and incoming.get("audio"):
        path, duration = None, None
        if client:
            path = client.download_media(incoming["audio"], media_dir)
            store.add_audio(session["respondent_id"], session["current"], path, None, str(now))
        incoming = {"audio": path or incoming["audio"], "duration_s": duration}

    messages = engine.handle(session, incoming, script, now)

    if session.get("delete_requested"):
        store.delete_respondent(session["respondent_id"])
        store.mark_opt_out(wa_phone, str(now))
    else:
        store.save_session(session, wa_phone)

    if client:
        client.send_messages(wa_phone, messages)
    return messages


@app.get("/")
def health():
    # Platform health check; reveals nothing sensitive.
    return {"status": "ok", "service": "acta-whatsapp-agent"}


@app.get("/webhook")
def verify(request: Request):
    params = request.query_params
    if (params.get("hub.mode") == "subscribe"
            and params.get("hub.verify_token") == _settings.verify_token):
        return Response(content=params.get("hub.challenge", ""), media_type="text/plain")
    return Response(status_code=403)


@app.post("/webhook")
async def receive(request: Request):
    body = await request.body()
    if _settings.app_secret and not whatsapp.verify_signature(
            _settings.app_secret, body, request.headers.get("X-Hub-Signature-256")):
        return Response(status_code=403)

    payload = await request.json()
    parsed = whatsapp.parse_incoming(payload)
    if parsed is None:
        return Response(status_code=200)  # status callback, nothing to do

    wa_phone, incoming = parsed
    store = Store(_settings.database_url)
    client = whatsapp.WhatsAppClient()
    try:
        process_incoming(store, _script, wa_phone, incoming, int(time.time()), client)
    except whatsapp.WhatsAppError as e:
        # Graph rejected the outbound reply. Log the code+message and still ack
        # with 200 so Meta doesn't retry and desync the session.
        print(f"[whatsapp send failed] {e}", flush=True)
    finally:
        store.close()
    return Response(status_code=200)
