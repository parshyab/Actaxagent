"""WhatsApp Cloud API glue.

Two layers, kept apart so the pure parts are testable without a network:
  - to_payload / parse_incoming / verify_signature  : pure functions
  - WhatsAppClient                                   : actual HTTP calls

The engine produces plain message dicts ({"type","body","options",...}); this
module turns them into Meta interactive payloads and back.
"""

from __future__ import annotations

import hashlib
import hmac
import os

import config


# --------------------------------------------------------------------------- #
# Pure: engine message -> Meta payload
# --------------------------------------------------------------------------- #
def to_payload(msg: dict, to: str) -> dict:
    base = {"messaging_product": "whatsapp", "to": to, "recipient_type": "individual"}

    if msg["type"] == "text":
        return {**base, "type": "text", "text": {"body": msg["body"]}}

    if msg["type"] == "buttons":
        buttons = [{"type": "reply", "reply": {"id": o["id"], "title": o["title"]}}
                   for o in msg["options"][:3]]
        interactive = {"type": "button",
                       "body": {"text": msg["body"]},
                       "action": {"buttons": buttons}}
        if msg.get("footer"):
            interactive["footer"] = {"text": msg["footer"]}
        return {**base, "type": "interactive", "interactive": interactive}

    if msg["type"] == "list":
        rows = [{"id": o["id"], "title": o["title"]} for o in msg["options"][:10]]
        interactive = {"type": "list",
                       "body": {"text": msg["body"]},
                       "action": {"button": msg.get("list_button", "Choose"),
                                  "sections": [{"title": "Options", "rows": rows}]}}
        if msg.get("footer"):
            interactive["footer"] = {"text": msg["footer"]}
        return {**base, "type": "interactive", "interactive": interactive}

    if msg["type"] == "video":
        video = {"id": msg["media_id"]}
        if msg.get("body"):
            video["caption"] = msg["body"]
        return {**base, "type": "video", "video": video}

    raise ValueError(f"cannot serialize message type: {msg['type']}")


def template_payload(to: str, name: str, lang: str = "en", params: list[str] | None = None) -> dict:
    """Invite (C0) / resume reminder templates — the only way to start or
    re-open a chat outside the 24-hour window."""
    components = []
    if params:
        components = [{"type": "body",
                       "parameters": [{"type": "text", "text": p} for p in params]}]
    return {"messaging_product": "whatsapp", "to": to, "type": "template",
            "template": {"name": name, "language": {"code": lang}, "components": components}}


# --------------------------------------------------------------------------- #
# Pure: Meta webhook payload -> (from_number, incoming)
# --------------------------------------------------------------------------- #
def parse_incoming(payload: dict) -> tuple[str, object] | None:
    """Return (wa_phone, incoming) or None if the webhook carries no user message
    (e.g. a delivery status). `incoming` is a string, or {"audio": media_id} for
    voice notes."""
    try:
        value = payload["entry"][0]["changes"][0]["value"]
        messages = value.get("messages")
        if not messages:
            return None
        m = messages[0]
    except (KeyError, IndexError, TypeError):
        return None

    frm = m.get("from")
    mtype = m.get("type")
    if mtype == "text":
        return frm, m["text"]["body"]
    if mtype == "interactive":
        inter = m["interactive"]
        if inter.get("type") == "button_reply":
            return frm, inter["button_reply"]["id"]
        if inter.get("type") == "list_reply":
            return frm, inter["list_reply"]["id"]
    if mtype == "button":  # template quick-reply button
        return frm, m["button"].get("payload") or m["button"].get("text")
    if mtype == "audio":
        return frm, {"audio": m["audio"]["id"]}
    return frm, ""  # unsupported type -> let the engine re-ask


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """Validate Meta's X-Hub-Signature-256 header (sha256=...)."""
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1])


# --------------------------------------------------------------------------- #
# Network layer
# --------------------------------------------------------------------------- #
class WhatsAppError(RuntimeError):
    """A non-2xx from Graph, carrying its error code and message for clean logs."""

    def __init__(self, status: int, code, message: str):
        self.status, self.code, self.message = status, code, message
        super().__init__(f"Graph {status} (#{code}): {message}")


class WhatsAppClient:
    def __init__(self, token: str | None = None, phone_number_id: str | None = None,
                 graph_api_version: str | None = None):
        s = config.get_settings()
        self.token = token or s.whatsapp_token
        self.phone_number_id = phone_number_id or s.phone_number_id
        self.graph = f"https://graph.facebook.com/{graph_api_version or s.graph_api_version}"

    def _client(self):
        import httpx
        # Force IPv4: some networks black-hole IPv6, and httpx hangs on Graph's
        # AAAA address until timeout. Binding an IPv4 source address avoids it.
        return httpx.Client(
            base_url=self.graph, timeout=15,
            headers={"Authorization": f"Bearer {self.token}"},
            transport=httpx.HTTPTransport(local_address="0.0.0.0"),
        )

    def send(self, payload: dict) -> dict:
        with self._client() as c:
            r = c.post(f"/{self.phone_number_id}/messages", json=payload)
            if r.status_code >= 400:
                try:
                    err = r.json().get("error", {})
                except Exception:
                    err = {}
                raise WhatsAppError(r.status_code, err.get("code"),
                                    err.get("message") or r.text[:300])
            return r.json()

    def send_messages(self, to: str, messages: list[dict]) -> None:
        for msg in messages:
            self.send(to_payload(msg, to))

    def download_media(self, media_id: str, dest_dir: str) -> str:
        """Fetch a voice note's bytes and save under dest_dir; returns the path."""
        os.makedirs(dest_dir, exist_ok=True)
        with self._client() as c:  # reuse the IPv4-forced, authed client
            meta = c.get(f"/{media_id}").json()
            url = meta["url"]
            data = c.get(url, timeout=30).content
        path = os.path.join(dest_dir, f"{media_id}.ogg")
        with open(path, "wb") as fh:
            fh.write(data)
        return path
