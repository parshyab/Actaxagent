"""Upload a media file to the WhatsApp Cloud API and print its media id.

The returned id is reusable for sending (e.g. the intro video). Put it in
script.yaml under config.intro_video_media_id. Re-run if WhatsApp ever reports
the media id as expired/not found.

    python scripts/upload_media.py assets/acta_explainer.mp4 --type video/mp4
"""

from __future__ import annotations

import argparse
import os
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", help="file to upload")
    ap.add_argument("--type", default="video/mp4", help="MIME type (default video/mp4)")
    args = ap.parse_args()

    s = config.get_settings().require()
    url = f"https://graph.facebook.com/{s.graph_api_version}/{s.phone_number_id}/media"
    # Force IPv4 (same reason as whatsapp.py: some networks black-hole IPv6).
    with httpx.Client(timeout=120, transport=httpx.HTTPTransport(local_address="0.0.0.0")) as c:
        with open(args.path, "rb") as fh:
            r = c.post(
                url,
                headers={"Authorization": f"Bearer {s.whatsapp_token}"},
                data={"messaging_product": "whatsapp", "type": args.type},
                files={"file": (os.path.basename(args.path), fh, args.type)},
            )
    if r.status_code >= 400:
        err = {}
        try:
            err = r.json().get("error", {})
        except Exception:
            pass
        print(f"FAILED {r.status_code} (#{err.get('code')}): {err.get('message') or r.text[:300]}")
        sys.exit(1)
    print(r.json().get("id"))


if __name__ == "__main__":
    main()
