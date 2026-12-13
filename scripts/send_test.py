"""Prove credentials and the phone number work before any webhook wiring.

    python scripts/send_test.py <to_number>              # hello_world template
    python scripts/send_test.py <to_number> "some text"  # free-form text

The hello_world template only works from Meta *public test* numbers. From a real
business number, send free-form text instead — which requires an open 24-hour
window (the recipient must have messaged the business first).

On a Graph API error it prints the error code and message and stops — it does
not retry in a loop.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import whatsapp  # noqa: E402

# A few common Cloud API errors, explained in one line each.
ERROR_HINTS = {
    190: "Access token is invalid or expired. Generate a fresh token in the Meta dashboard.",
    100: "A parameter or object is wrong — a bad PHONE_NUMBER_ID (check it belongs to your WABA "
         "and the token has access), or a malformed recipient number (digits only, country code, no +).",
    131030: "Recipient not in the allowed list. On a test number, add this number under "
            "WhatsApp > API Setup > recipient phone numbers first.",
    131026: "Message undeliverable — the recipient may not have WhatsApp, or opted out.",
    131047: "Outside the 24-hour window — the recipient must message the business first, "
            "or send an approved template instead of free-form text.",
    131058: "hello_world only works from Meta public test numbers. From a real number, "
            "send free-form text within an open 24-hour window, or an approved template.",
    133010: "Phone number not registered. Finish registration in the dashboard.",
    368: "Temporarily blocked for policy reasons.",
}


def main() -> int:
    if len(sys.argv) not in (2, 3):
        print('usage: python scripts/send_test.py <to_number> ["free-form text"]')
        return 2
    to = sys.argv[1].lstrip("+").replace(" ", "")
    text = sys.argv[2] if len(sys.argv) == 3 else None

    config.get_settings().require()  # loud if any credential is missing
    client = whatsapp.WhatsAppClient()
    if text:
        payload = whatsapp.to_payload({"type": "text", "body": text}, to)
    else:
        payload = whatsapp.template_payload(to, "hello_world", lang="en_US")

    try:
        resp = client.send(payload)
    except Exception as exc:  # noqa: BLE001 — we want to surface any failure clearly
        import httpx
        if isinstance(exc, httpx.HTTPStatusError):
            try:
                err = exc.response.json().get("error", {})
            except Exception:
                err = {}
            code = err.get("code")
            print(f"Graph API error {code} ({exc.response.status_code}): {err.get('message')}")
            if err.get("error_data", {}).get("details"):
                print("  details:", err["error_data"]["details"])
            if code in ERROR_HINTS:
                print("  →", ERROR_HINTS[code])
            print("  (not retrying — fix the above and run again)")
        else:
            print(f"Request failed: {type(exc).__name__}: {exc}")
        return 1

    msg_id = (resp.get("messages") or [{}])[0].get("id", "?")
    kind = "text" if text else "hello_world template"
    print(f"Sent {kind} to {to}. message id: {msg_id}")
    print("Check your phone — confirm it arrived.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
