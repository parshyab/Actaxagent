"""Daily export: one JSON record per completed respondent (the shape the Orbit
twin builder ingests) plus a payout CSV that excludes flagged and failed records.
"""

from __future__ import annotations

import csv
import json
import os

import quality
from engine import get_field


def build_record(session: dict, script: dict, quality_result: dict) -> dict:
    a = session["answers"]
    consent = session.get("consent", {})

    profile = dict(a.get("profile", {}))
    profile.setdefault("city_tier", None)  # derived later from city, not in v1

    memory_src = get_field(a, "memory.big_purchase_story")
    if isinstance(memory_src, dict):
        memory = {
            "big_purchase_story": "<voice note stored, pending transcription>",
            "voice_path": memory_src.get("audio"),
            "voice_duration_s": memory_src.get("duration_s"),
        }
    else:
        memory = {"big_purchase_story": memory_src, "voice_path": None, "voice_duration_s": None}

    record = {
        "respondent_id": session["respondent_id"],
        "script_version": session["script_version"],
        "completed_at": session.get("completed_at"),
        "consent": {
            "version": consent.get("version", "v1"),
            "at": consent.get("at"),
            "recontact": consent.get("recontact"),
        },
        "language": session["language"],
        "profile": profile,
        "channels": a.get("channels", {}),
        "qcom": a.get("qcom"),
        "last_purchase": a.get("last_purchase"),
        "drivers": a.get("drivers"),
        "behaviour": a.get("behaviour", {}),
        "media_household": a.get("media_household"),
        "memory": memory,
        "quality": quality_result,
    }
    return record


def export_completed(store, script: dict, out_dir: str) -> dict:
    """Write records.json and payouts.csv. Returns a small summary."""
    os.makedirs(out_dir, exist_ok=True)
    sessions = store.completed_sessions()

    records: list[dict] = []
    payouts: list[dict] = []
    seen_phones: set[str] = set()
    seen_upis: set[str] = set()

    for s in sessions:
        upi = store.upi_for(s["respondent_id"])
        if upi:
            s.setdefault("payout", {})["upi"] = upi
        qr = quality.evaluate(s, script, seen_upis=seen_upis, wa_phone=None)
        records.append(build_record(s, script, qr))
        if upi:
            seen_upis.add(upi)
        if quality.payout_eligible(qr):
            payouts.append({
                "respondent_id": s["respondent_id"],
                "upi": upi or "",
                "amount": script.get("config", {}).get("payout_amount", ""),
            })

    with open(os.path.join(out_dir, "records.json"), "w", encoding="utf-8") as fh:
        json.dump(records, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out_dir, "payouts.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["respondent_id", "upi", "amount"])
        w.writeheader()
        w.writerows(payouts)

    return {"records": len(records), "payouts": len(payouts)}
