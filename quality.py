"""Quality flags, computed once a survey completes (questionnaire doc, page 18-19).

Only records that pass become twin anchors; flagged records are reviewed by a
person before payment. A failed attention check or a duplicate excludes the
record from payout outright; the softer flags mark it for review.
"""

from __future__ import annotations

from engine import get_field, resolve_options, _step

# flags that block payout outright (vs. flags that only mark for review)
BLOCKING = {"attention_fail", "duplicate"}


def _median(xs: list[float]) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2


def attention_pass(session: dict, script: dict) -> bool:
    for s in script["steps"]:
        if s.get("attention_check"):
            return get_field(session["answers"], s["field"]) == s.get("correct")
    return True


def _single_choice_positions(session: dict, script: dict) -> list[int]:
    """Index of the chosen option for each single-choice (non-loop, non-check)
    list/buttons answer — used to detect straight-lining."""
    positions: list[int] = []
    for s in script["steps"]:
        if s["type"] not in ("list", "buttons") or s.get("attention_check"):
            continue
        ans = get_field(session["answers"], s["field"])
        if not isinstance(ans, str) or ans in ("skipped", "missing"):
            continue
        opts = resolve_options(s, session, script)
        ids = [o["id"] for o in opts]
        if ans in ids:
            positions.append(ids.index(ans))
    return positions


def evaluate(session: dict, script: dict,
             seen_phones: set[str] | None = None,
             seen_upis: set[str] | None = None,
             wa_phone: str | None = None) -> dict:
    flags: list[str] = []

    passed = attention_pass(session, script)
    if not passed:
        flags.append("attention_fail")

    # Speeding: median under 2 seconds per tapped answer
    timings = session.get("timings", [])
    if timings and _median(timings) < 2.0:
        flags.append("speeding")

    # Straight-lining: same option position on 80%+ of single-choice lists
    positions = _single_choice_positions(session, script)
    if len(positions) >= 5:
        top = max(set(positions), key=positions.count)
        if positions.count(top) / len(positions) >= 0.8:
            flags.append("straight_lining")

    # Voice note under 10 seconds or missing
    story = get_field(session["answers"], "memory.big_purchase_story")
    if isinstance(story, dict):
        if (story.get("duration_s") or 0) < 10:
            flags.append("short_voice")
    elif not story or story in ("skipped", "missing"):
        flags.append("short_voice")

    # Consistency: S5 "I don't buy these" but M3-0 said Yes
    if (get_field(session["answers"], "channels.primary.beauty") == "dont_buy"
            and get_field(session["answers"], "beauty_buyer_3m") == "yes"):
        flags.append("inconsistent_beauty")

    # Duplicate: same phone or UPI already seen
    upi = session.get("payout", {}).get("upi")
    if (seen_phones and wa_phone and wa_phone in seen_phones) or (
            seen_upis and upi and upi in seen_upis):
        flags.append("duplicate")

    return {"attention_pass": passed, "flags": flags}


def payout_eligible(quality_result: dict) -> bool:
    """Payable only if it passed the attention check and carries no flags."""
    return quality_result["attention_pass"] and not quality_result["flags"]
