"""Step 2-3 checks: engine flows, branches, keywords, re-ask, resume."""

import copy

import engine
from engine import get_field
from helpers import FULL_PLAN, drive


def test_happy_path_completes(script):
    s = drive(script, FULL_PLAN)
    assert s["status"] == "completed"
    assert get_field(s["answers"], "profile.age_band") == "25_34"
    assert get_field(s["answers"], "channels.used") == ["kirana", "quick_delivery"]
    assert get_field(s["answers"], "channels.freq") == {"kirana": "weekly", "quick_delivery": "daily"}
    assert get_field(s["answers"], "qcom.primary_app") == "blinkit"
    assert get_field(s["answers"], "last_purchase.product_raw").startswith("Minimalist")
    assert get_field(s["answers"], "behaviour.attention_check_1") == "blue"
    # consent recorded with version + timestamp; payout stored separately
    assert s["consent"]["version"] == "v1" and s["consent"]["at"] is not None
    assert s["consent"]["recontact"] is True
    assert s["payout"]["upi"] == "test@okaxis"
    assert "payout_upi" not in s["answers"]  # never mixed into research answers


def test_beauty_screenout_skips_module3(script):
    plan = copy.deepcopy(FULL_PLAN)
    plan["M3-0"] = "no"
    s = drive(script, plan)
    assert s["status"] == "completed"
    assert get_field(s["answers"], "last_purchase.product_raw") is None
    assert get_field(s["answers"], "last_purchase.main_reason") is None
    # Module 4 onward still ran
    assert get_field(s["answers"], "drivers.channel_driver_1") == "genuine"


def test_non_qcom_user_skips_module2b(script):
    plan = copy.deepcopy(FULL_PLAN)
    plan["S1"] = ["kirana", "done"]
    plan["S2"] = ["weekly"]
    plan["S4"] = plan["S5"] = plan["S6"] = "kirana"
    plan["M3-2"] = "kirana"
    s = drive(script, plan)
    assert s["status"] == "completed"
    assert get_field(s["answers"], "qcom.primary_app") is None
    assert get_field(s["answers"], "channels.qcom_apps") is None


def test_consent_no_opts_out_and_stores_nothing(script):
    s = engine.new_session(script, "r_c", now=0)
    engine.first_message(s, script, now=0)
    engine.handle(s, "yes", script, now=1)       # C0
    engine.handle(s, "en", script, now=2)        # C1
    out = engine.handle(s, "no_thanks", script, now=3)  # C2
    assert s["status"] == "opted_out"
    assert "profile" not in s["answers"]
    assert "last_purchase" not in s["answers"]
    assert out[-1].get("closing") is True


def test_underage_ends(script):
    s = engine.new_session(script, "r_u", now=0)
    engine.first_message(s, script, now=0)
    for v in ("yes", "en", "agree"):
        engine.handle(s, v, script, now=1)
    engine.handle(s, "no", script, now=2)  # C3 -> No
    assert s["status"] == "ended"


def test_reask_once_then_missing(script):
    s = engine.new_session(script, "r_r", now=0)
    engine.first_message(s, script, now=0)
    for v in ("yes", "en", "agree", "yes"):   # advance to P1
        engine.handle(s, v, script, now=1)
    assert s["current"] == "P1"
    engine.handle(s, "zzzzz", script, now=2)  # 1st unmatched -> re-ask
    assert s["current"] == "P1"
    engine.handle(s, "zzzzz", script, now=3)  # 2nd unmatched -> store missing, advance
    assert get_field(s["answers"], "profile.age_band") == "missing"
    assert s["current"] == "P2"


def _to_p1(script):
    s = engine.new_session(script, "r_k", now=0)
    engine.first_message(s, script, now=0)
    for v in ("yes", "en", "agree", "yes"):
        engine.handle(s, v, script, now=1)
    assert s["current"] == "P1"
    return s


def test_keyword_stop(script):
    s = _to_p1(script)
    out = engine.handle(s, "STOP", script, now=2)
    assert s["status"] == "stopped" and s["do_not_contact"] is True
    assert out[0].get("closing") is True


def test_keyword_delete(script):
    s = _to_p1(script)
    engine.handle(s, "DELETE", script, now=2)
    assert s["status"] == "deleted" and s["delete_requested"] is True


def test_keyword_skip_stores_skipped(script):
    s = _to_p1(script)
    engine.handle(s, "SKIP", script, now=2)
    assert get_field(s["answers"], "profile.age_band") == "skipped"
    assert s["current"] == "P2"


def test_keyword_skip_blocked_on_consent(script):
    s = engine.new_session(script, "r_sk", now=0)
    engine.first_message(s, script, now=0)
    engine.handle(s, "yes", script, now=1)  # C0 -> C1
    engine.handle(s, "en", script, now=2)   # C1 -> C2
    assert s["current"] == "C2"
    engine.handle(s, "SKIP", script, now=3)
    assert s["current"] == "C2"              # consent cannot be skipped
    assert s["consent"] == {}


def test_keyword_pause_then_resume(script):
    s = _to_p1(script)
    engine.handle(s, "PAUSE", script, now=2)
    assert s["status"] == "paused"
    engine.handle(s, "25_34", script, now=3)  # any reply resumes AND is answered
    assert s["status"] == "active"
    assert get_field(s["answers"], "profile.age_band") == "25_34"


def test_keyword_help_keeps_place(script):
    s = _to_p1(script)
    out = engine.handle(s, "HELP", script, now=2)
    assert s["status"] == "active"
    assert s["current"] == "P1"
    assert any(m["step"] == "P1" for m in out)  # question is re-rendered


def test_keyword_language_switch_returns(script):
    s = _to_p1(script)
    engine.handle(s, "LANGUAGE", script, now=2)
    assert s["current"] == "C1"
    engine.handle(s, "hi", script, now=3)
    assert s["language"] == "hi"
    assert s["current"] == "P1"  # returns to where the user was


def test_multi_select_loop_collects_until_done(script):
    s = engine.new_session(script, "r_l", now=0)
    engine.first_message(s, script, now=0)
    for v in ("yes", "en", "agree", "yes",      # to P1
              "25_34", "woman", "Guwahati", "781001", "3_4", "yes",
              "salaried", "50k_1l", "me", "iphone"):
        engine.handle(s, v, script, now=1)
    assert s["current"] == "S1"
    engine.handle(s, "kirana", script, now=2)
    engine.handle(s, "supermarket", script, now=3)
    engine.handle(s, "done", script, now=4)
    assert get_field(s["answers"], "channels.used") == ["kirana", "supermarket"]
