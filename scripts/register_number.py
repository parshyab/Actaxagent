"""Register the ACTA phone number for Cloud API (sets its 2-step PIN).

    python scripts/register_number.py

Calls POST /{ACTA_PHONE_NUMBER_ID}/register with messaging_product=whatsapp and
the number's 6-digit 2-step PIN. The PIN is typed interactively (hidden) and is
NEVER printed, logged or saved anywhere.

Run this ONLY when you are told to — e.g. after the ACTA display name is approved
and you are switching PHONE_NUMBER_ID back to the ACTA number.

Reads from .env / environment:
    WHATSAPP_TOKEN, GRAPH_API_VERSION, ACTA_PHONE_NUMBER_ID

On a Graph API error it prints the code and message and stops — no retry loop.
"""

from __future__ import annotations

import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402

# A few common registration errors, explained in one line each.
ERROR_HINTS = {
    190: "Access token is invalid or expired. Generate a fresh token in the Meta dashboard.",
    200: "API access blocked / token lacks whatsapp_business_management permission. Refresh the token.",
    100: "Check ACTA_PHONE_NUMBER_ID — Graph says the object doesn't exist for this token.",
    133005: "Wrong 2-step PIN, or too many attempts. Reset the PIN in the dashboard if unsure.",
    133016: "Number was recently deregistered — wait a few minutes, then try again.",
}


def main() -> int:
    s = config.get_settings()  # loads .env
    token = s.whatsapp_token
    version = s.graph_api_version
    pnid = os.environ.get("ACTA_PHONE_NUMBER_ID")

    missing = [name for name, val in
               (("WHATSAPP_TOKEN", token), ("ACTA_PHONE_NUMBER_ID", pnid)) if not val]
    if missing:
        print("Missing required value(s): " + ", ".join(missing))
        print("Add them to .env, then run again.")
        return 2

    pin = getpass.getpass(f"Enter the 6-digit 2-step PIN for {pnid} (hidden): ").strip()
    if not (pin.isdigit() and len(pin) == 6):
        print("PIN must be exactly 6 digits. Nothing was sent.")
        return 2

    import httpx  # noqa: E402

    url = f"https://graph.facebook.com/{version}/{pnid}/register"
    try:
        # Force IPv4 (some networks black-hole IPv6 and httpx hangs on Graph's AAAA).
        with httpx.Client(timeout=30,
                          transport=httpx.HTTPTransport(local_address="0.0.0.0")) as c:
            r = c.post(url,
                       json={"messaging_product": "whatsapp", "pin": pin},
                       headers={"Authorization": f"Bearer {token}"})
    finally:
        pin = None  # drop the PIN as soon as the request has been sent

    if r.status_code < 400:
        print(f"OK: {pnid} registered for Cloud API (HTTP {r.status_code}).")
        return 0

    try:
        err = r.json().get("error", {})
    except Exception:
        err = {}
    code = err.get("code")
    print(f"Graph API error {code} ({r.status_code}): {err.get('message') or r.text[:300]}")
    if code in ERROR_HINTS:
        print("  →", ERROR_HINTS[code])
    print("  (not retrying — fix the above and run again)")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
