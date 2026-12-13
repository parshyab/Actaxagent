"""Run the whole survey in the terminal, no WhatsApp number needed.

    python simulate.py                 # English
    python simulate.py --lang hi       # start in another declared language
    python simulate.py --show-record   # print the JSON record at the end

Answer by typing the option number, the option id, or the text. For a voice
question, type `/voice 45` to simulate a 45-second voice note (or just type an
answer — text is accepted). Keywords (STOP, DELETE, SKIP, PAUSE, HELP,
LANGUAGE) work exactly as on WhatsApp.
"""

from __future__ import annotations

import argparse
import json
import os
import time

import engine
import quality
from export import build_record

HERE = os.path.dirname(__file__)


def _print(messages: list[dict]) -> None:
    for m in messages:
        print("\n✉️  " + m["body"])
        for i, o in enumerate(m.get("options", []), 1):
            print(f"      {i}. {o['title']}  [{o['id']}]")
        if m.get("footer"):
            print(f"      ({m['footer']})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", default=os.path.join(HERE, "script.yaml"))
    ap.add_argument("--lang", default="en")
    ap.add_argument("--show-record", action="store_true")
    args = ap.parse_args()

    script = engine.load_script(args.script)
    session = engine.new_session(script, "r_sim", now=int(time.time()))
    session["language"] = args.lang

    _print(engine.first_message(session, script, now=int(time.time())))

    while not engine.is_terminal(session):
        try:
            raw = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n(ended)")
            return
        if raw.startswith("/voice"):
            parts = raw.split()
            dur = float(parts[1]) if len(parts) > 1 else 45.0
            incoming = {"audio": "sim-voice.ogg", "duration_s": dur}
        else:
            incoming = raw
        _print(engine.handle(session, incoming, script, now=int(time.time())))

    print(f"\n── status: {session['status']} ──")
    if args.show_record and session["status"] == "completed":
        qr = quality.evaluate(session, script)
        print("\nquality:", qr, "| payout_eligible:", quality.payout_eligible(qr))
        print(json.dumps(build_record(session, script, qr), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
