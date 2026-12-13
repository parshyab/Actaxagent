"""Step 1 check: the script is valid before any code runs on it.

Every id unique, every branch/option reference resolves, every when-expression
parses, and every label fits WhatsApp's limits (buttons <=3 x 20 chars, lists
<=10 rows x 24 chars).
"""

import engine

BUTTON_MAX_OPTIONS = 3
BUTTON_MAX_CHARS = 20
LIST_MAX_ROWS = 10
LIST_MAX_CHARS = 24


def test_ids_unique(script):
    ids = [s["id"] for s in script["steps"]]
    assert len(ids) == len(set(ids))


def test_every_step_has_english_text(script):
    for s in script["steps"]:
        assert "en" in s["text"], f"{s['id']} missing English text"


def test_declared_languages_present_for_every_step(script):
    for lang in script["languages"]:
        for s in script["steps"]:
            assert lang in s["text"], f"{s['id']} missing '{lang}' translation"


def test_button_limits(script):
    for s in script["steps"]:
        if s["type"] != "buttons":
            continue
        opts = s.get("options", [])
        assert len(opts) <= BUTTON_MAX_OPTIONS, f"{s['id']} has >3 buttons"
        for o in opts:
            for lang, title in o["title"].items():
                assert len(title) <= BUTTON_MAX_CHARS, f"{s['id']}/{o['id']} '{title}' >20 chars"


def test_list_limits(script):
    for s in script["steps"]:
        if s["type"] not in ("list", "list_loop", "list_foreach"):
            continue
        opts = s.get("options", [])
        static_rows = len(opts) + len(s.get("options_extra", []))
        if opts:  # steps with options_from are sized at runtime from channels.used (<=10)
            assert static_rows <= LIST_MAX_ROWS, f"{s['id']} has >10 rows"
        for o in opts:
            for lang, title in o["title"].items():
                assert len(title) <= LIST_MAX_CHARS, f"{s['id']}/{o['id']} '{title}' >24 chars"
        for o in s.get("options_extra", []):
            for lang, title in o["title"].items():
                assert len(title) <= LIST_MAX_CHARS, f"{s['id']}/{o['id']} '{title}' >24 chars"


def test_done_option_exists_for_loops(script):
    for s in script["steps"]:
        if s["type"] != "list_loop":
            continue
        ids = {o["id"] for o in s["options"]}
        assert s["done_option"] in ids, f"{s['id']} done_option not in options"


def test_when_expressions_parse(script):
    for s in script["steps"]:
        expr = s.get("when")
        if expr:
            # must evaluate against an empty answer set without raising
            engine.eval_when(expr, {})


def test_option_references_resolve(script):
    fields = {s.get("field") for s in script["steps"]}
    step_ids = {s["id"] for s in script["steps"]}
    for s in script["steps"]:
        if "options_from" in s:
            assert s["options_from"] in fields, f"{s['id']} options_from unknown field"
        if "options_from_step" in s:
            assert s["options_from_step"] in step_ids, f"{s['id']} options_from_step unknown"
        if "options_exclude" in s:
            assert s["options_exclude"] in fields, f"{s['id']} options_exclude unknown field"
        if "foreach" in s:
            assert s["foreach"] in fields, f"{s['id']} foreach unknown field"


def test_on_actions_reference_real_closes(script):
    closes = set(script["closes"])
    for s in script["steps"]:
        for _oid, action in (s.get("on") or {}).items():
            if "end" in action:
                assert action["end"] in closes, f"{s['id']} end -> unknown close"
            if "show" in action:
                assert action["show"] in script["_by_id"], f"{s['id']} show -> unknown step"


def test_attention_check_has_correct_answer(script):
    for s in script["steps"]:
        if s.get("attention_check"):
            ids = {o["id"] for o in s["options"]}
            assert s["correct"] in ids
