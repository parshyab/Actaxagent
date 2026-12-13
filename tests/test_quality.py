"""Step 9 check: each quality flag fires on a crafted bad record and stays
silent on a clean one."""

import copy

import quality
from helpers import FULL_PLAN, drive


def clean_session(script):
    return drive(script, FULL_PLAN)


def test_clean_record_has_no_flags(script):
    s = clean_session(script)
    qr = quality.evaluate(s, script)
    assert qr["attention_pass"] is True
    assert qr["flags"] == []
    assert quality.payout_eligible(qr) is True


def test_attention_fail_excludes_from_payout(script):
    plan = copy.deepcopy(FULL_PLAN)
    plan["AC1"] = "red"
    s = drive(script, plan)
    qr = quality.evaluate(s, script)
    assert qr["attention_pass"] is False
    assert "attention_fail" in qr["flags"]
    assert quality.payout_eligible(qr) is False


def test_speeding_flag(script):
    s = clean_session(script)
    s["timings"] = [1.0] * 20          # median < 2s per tap
    qr = quality.evaluate(s, script)
    assert "speeding" in qr["flags"]


def test_straight_lining_flag(script):
    s = clean_session(script)
    # force the first option (position 0) on every single-choice list/buttons
    for st in script["steps"]:
        if st["type"] in ("list", "buttons") and not st.get("attention_check"):
            from engine import resolve_options, set_field, get_field
            if get_field(s["answers"], st["field"]) is None:
                continue
            opts = resolve_options(st, s, script)
            if opts:
                set_field(s["answers"], st["field"], opts[0]["id"])
    qr = quality.evaluate(s, script)
    assert "straight_lining" in qr["flags"]


def test_short_voice_flag(script):
    plan = copy.deepcopy(FULL_PLAN)
    plan["V1"] = {"audio": "v.ogg", "duration_s": 4}  # under 10s
    s = drive(script, plan)
    qr = quality.evaluate(s, script)
    assert "short_voice" in qr["flags"]


def test_consistency_flag(script):
    s = clean_session(script)
    from engine import set_field
    set_field(s["answers"], "channels.primary.beauty", "dont_buy")
    set_field(s["answers"], "beauty_buyer_3m", "yes")
    qr = quality.evaluate(s, script)
    assert "inconsistent_beauty" in qr["flags"]


def test_duplicate_flag(script):
    s = clean_session(script)
    qr = quality.evaluate(s, script, seen_upis={"test@okaxis"})
    assert "duplicate" in qr["flags"]
    assert quality.payout_eligible(qr) is False
