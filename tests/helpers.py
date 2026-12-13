"""Shared test helpers: a happy-path plan and a driver that auto-answers it."""

import engine

# A full happy path: a quick-commerce user who is also a beauty buyer, so every
# module and every conditional sub-branch is exercised.
FULL_PLAN = {
    "C0": "yes", "C1": "en", "C2": "agree", "C3": "yes",
    "P1": "25_34", "P2": "woman", "P3": "Guwahati", "P4": "781001",
    "P5": "3_4", "P6": "yes", "P7": "salaried", "P8": "50k_1l", "P9": "me", "P10": "iphone",
    "S1": ["kirana", "quick_delivery", "done"],
    "S2": ["weekly", "daily"],
    "S3": ["blinkit", "done"],
    "S4": "quick_delivery", "S5": "quick_delivery", "S6": "kirana",
    "S7": "upi",
    "S8": ["amazon_prime", "done"],
    "S9": "Only fresh veg in person",
    "Q1": "blinkit", "Q2": "2_3", "Q3": "17_21", "Q4": "weekday",
    "Q5": ["milk_bread_eggs", "snacks_drinks", "done"],
    "Q6": "200_399", "Q7": "last_minute", "Q8": "need_now", "Q9": "yes",
    "Q10": "Chocolates, saw them at checkout",
    "Q11": "sometimes", "Q12": "fastest", "Q13": "yes", "Q14": "order_less",
    "Q15": "depends", "Q16": "1k_3k",
    "Q17": ["fresh_veg", "done"],
    "Q18": "little_less", "Q19": "high_fees", "Q20": "Lower the fees",
    "M3-0": "yes", "M3-1": "Minimalist niacinamide serum", "M3-2": "quick_delivery",
    "M3-3": "500_999", "M3-4": "no", "M3-5": "first_time", "M3-6": "instagram",
    "M3-7": "a_lot", "M3-8": ["app_reviews", "youtube", "done"],
    "M3-9": "few_days", "M3-10": "good_reviews", "M3-11": "A bit pricey", "M3-12": "yes",
    "D1": "genuine", "D2": "lowest_price", "D3": "reviews", "D4": "a_lot", "D5": "once_twice",
    "PR1": "wait_offer", "PR2": "maybe", "PR3": "sometimes", "PR4": "11_25",
    "SW1": "yes", "SW2": "Left Brand X, too costly", "SW3": "Dropped app Y",
    "AC1": "blue",
    "MD1": "instagram", "MD2": "2_4", "MD3": "instagram_reels", "MD4": "english",
    "H1": "only_me", "H2": "friends", "H3": "sometimes",
    "V1": {"audio": "voice.ogg", "duration_s": 45},
    "V2": "yes", "V3": "test@okaxis",
}


def drive(script, plan, lang="en", respondent_id="r_test123", step_seconds=5):
    """Run the survey to a terminal state, auto-answering from `plan`."""
    s = engine.new_session(script, respondent_id, now=0)
    s["language"] = lang
    engine.first_message(s, script, now=0)
    now, guard = 0, 0
    while not engine.is_terminal(s):
        guard += 1
        assert guard < 600, f"stuck at {s['current']}"
        cur = s["current"]
        assert cur in plan, f"no plan entry for step {cur}"
        val = plan[cur]
        vals = val if isinstance(val, list) else [val]
        for v in vals:
            now += step_seconds
            engine.handle(s, v, script, now=now)
            if s["current"] != cur or engine.is_terminal(s):
                break
    return s
