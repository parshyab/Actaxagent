"""Intro video step: the engine emits a WhatsApp video message after opt-in when
a media id is configured, auto-advances past it, and skips it cleanly when not
configured. Also checks the outbound video payload shape."""

import engine
import whatsapp
from conftest import SCRIPT_PATH


def _fresh(media):
    s = engine.load_script(SCRIPT_PATH)
    s.setdefault("config", {})["intro_video_media_id"] = media
    return s


def _opt_in(script):
    sess = engine.new_session(script, "r_vid", now=0)
    engine.first_message(sess, script, now=0)   # C0 invite
    return engine.handle(sess, "yes", script, now=5), sess   # tap "Yes, tell me more"


def test_video_payload_shape():
    msg = {"type": "video", "media_id": "MID123", "body": "A quick intro to ACTA"}
    p = whatsapp.to_payload(msg, "919000000000")
    assert p["type"] == "video"
    assert p["video"]["id"] == "MID123"
    assert p["video"]["caption"] == "A quick intro to ACTA"


def test_video_payload_without_caption():
    p = whatsapp.to_payload({"type": "video", "media_id": "M", "body": ""}, "919000000000")
    assert p["video"]["id"] == "M"
    assert "caption" not in p["video"]


def test_intro_video_shown_when_configured():
    script = _fresh("MID123")
    out, sess = _opt_in(script)
    vids = [m for m in out if m.get("type") == "video"]
    assert len(vids) == 1, "expected exactly one video message after opt-in"
    assert vids[0]["media_id"] == "MID123"
    assert sess["current"] == "C1", "flow must auto-advance to the language step"


def test_no_video_when_unconfigured():
    script = _fresh("")
    out, sess = _opt_in(script)
    assert not any(m.get("type") == "video" for m in out), "no video when media id is empty"
    assert sess["current"] == "C1"
