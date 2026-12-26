"""Generate a WhatsApp click-to-chat QR for participants.

Scanning the QR opens a WhatsApp chat with the ACTA number and a prefilled
message; when the participant sends it, the 24h window opens and the survey
begins. The link is tied to the phone number, so the QR stays valid no matter
where the backend runs.

    python scripts/make_qr.py
    python scripts/make_qr.py --phone 919395615982 --text "Hi" --out assets/acta_whatsapp_qr.png
"""

from __future__ import annotations

import argparse
import os
import urllib.parse

import qrcode
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# +91 93956 15982 — the ACTA WhatsApp sender (international format, no +).
DEFAULT_PHONE = "919395615982"
DEFAULT_TEXT = "Hi"


def build_link(phone: str, text: str) -> str:
    base = f"https://wa.me/{phone}"
    if text:
        return base + "?text=" + urllib.parse.quote(text)
    return base


def make_qr(link: str, caption: str, out_path: str) -> None:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=12, border=3)
    qr.add_data(link)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    # Add a caption strip beneath the QR.
    pad = 24
    strip_h = 90
    w, h = img.size
    canvas = Image.new("RGB", (w, h + strip_h), "white")
    canvas.paste(img, (0, 0))
    draw = ImageDraw.Draw(canvas)

    def _font(size: int):
        for name in ("Arial.ttf", "Helvetica.ttf", "DejaVuSans.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except Exception:
                continue
        return ImageFont.load_default()

    line1 = "Scan to join the ACTA study on WhatsApp"
    line2 = caption
    f1, f2 = _font(22), _font(18)
    for text, font, y in ((line1, f1, h + 14), (line2, f2, h + 48)):
        tw = draw.textlength(text, font=font)
        draw.text(((w - tw) / 2, y), text, fill="black", font=font)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    canvas.save(out_path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phone", default=DEFAULT_PHONE)
    ap.add_argument("--text", default=DEFAULT_TEXT)
    ap.add_argument("--out", default=os.path.join(HERE, "assets", "acta_whatsapp_qr.png"))
    args = ap.parse_args()

    link = build_link(args.phone, args.text)
    pretty = "+" + args.phone if args.phone.isdigit() else args.phone
    make_qr(link, pretty, args.out)
    print("link:", link)
    print("saved:", args.out)


if __name__ == "__main__":
    main()
