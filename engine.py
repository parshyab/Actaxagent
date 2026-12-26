"""Survey state machine.

A pure function of (session, incoming reply) -> (session, outgoing messages).
No network, no database, no clock of its own: the caller passes `now`. This is
what lets every branch be tested without a phone (see tests/test_engine.py) and
run in the terminal (simulate.py).

The engine follows script.yaml exactly. It never invents or rewords a question.
Typed answers are matched to options by simple rules only (option number, exact
or near-exact text); anything it cannot map gets one re-ask, then is stored as
missing (build plan, assumption A4 — no LLM in v1).
"""

from __future__ import annotations

import ast
import re
from typing import Any

import yaml

KEYWORDS = {"STOP", "DELETE", "SKIP", "PAUSE", "HELP", "LANGUAGE", "START"}
NO_SKIP = {"C0", "C1", "C2", "C3"}  # consent / language / age gate cannot be skipped


# --------------------------------------------------------------------------- #
# Script loading
# --------------------------------------------------------------------------- #
class _ScriptLoader(yaml.SafeLoader):
    """Like SafeLoader, but only true/false are booleans. Option ids such as
    `yes`/`no` and the `on:` actions key stay strings (YAML 1.1 would otherwise
    coerce yes/no/on/off to bools)."""


for _ch in list(_ScriptLoader.yaml_implicit_resolvers):
    _ScriptLoader.yaml_implicit_resolvers[_ch] = [
        (tag, rx) for (tag, rx) in _ScriptLoader.yaml_implicit_resolvers[_ch]
        if tag != "tag:yaml.org,2002:bool"
    ]
_ScriptLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)


def load_script(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        script = yaml.load(fh, Loader=_ScriptLoader)
    script["_by_id"] = {s["id"]: s for s in script["steps"]}
    script["_order"] = [s["id"] for s in script["steps"]]
    return script


def _step(script: dict, step_id: str) -> dict:
    return script["_by_id"][step_id]


# --------------------------------------------------------------------------- #
# Dotted field access  (answers["qcom.last.order_value"] lives nested-or-flat)
# --------------------------------------------------------------------------- #
def get_field(answers: dict, path: str) -> Any:
    cur: Any = answers
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def set_field(answers: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    cur = answers
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


# --------------------------------------------------------------------------- #
# Safe condition evaluator for `when:` expressions
# Supports: == != , in , not in , and/or/not , names (dotted), literals, lists.
# No function calls, no attribute calls, no arithmetic — just enough for branches.
# --------------------------------------------------------------------------- #
def _name_to_path(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _name_to_path(node.value) + "." + node.attr
    raise ValueError("unsupported name in condition")


def _eval(node: ast.AST, answers: dict) -> Any:
    if isinstance(node, ast.Expression):
        return _eval(node.body, answers)
    if isinstance(node, ast.BoolOp):
        vals = [_eval(v, answers) for v in node.values]
        if isinstance(node.op, ast.And):
            return all(vals)
        return any(vals)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not _eval(node.operand, answers)
    if isinstance(node, ast.Compare):
        left = _eval(node.left, answers)
        assert len(node.ops) == 1, "chained comparisons not supported"
        op, right_node = node.ops[0], node.comparators[0]
        right = _eval(right_node, answers)
        if isinstance(op, ast.Eq):
            return left == right
        if isinstance(op, ast.NotEq):
            return left != right
        if isinstance(op, ast.In):
            return left in (right or [])
        if isinstance(op, ast.NotIn):
            return left not in (right or [])
        raise ValueError("unsupported comparator")
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval(e, answers) for e in node.elts]
    if isinstance(node, (ast.Name, ast.Attribute)):
        return get_field(answers, _name_to_path(node))
    raise ValueError(f"unsupported expression node: {type(node).__name__}")


def eval_when(expr: str | None, answers: dict) -> bool:
    if not expr:
        return True
    tree = ast.parse(expr, mode="eval")
    return bool(_eval(tree, answers))


# --------------------------------------------------------------------------- #
# Text & option resolution
# --------------------------------------------------------------------------- #
def _t(textmap: dict, lang: str) -> str:
    """Pick a language, falling back to English (A3: no runtime translation)."""
    if not isinstance(textmap, dict):
        return str(textmap)
    return textmap.get(lang) or textmap.get("en") or next(iter(textmap.values()), "")


def _label_for(script: dict, option_field_or_step: str, option_id: str, lang: str,
               by_step: bool = False) -> str:
    """Find a human label for an option id, from the step that defines it."""
    for s in script["steps"]:
        if (by_step and s["id"] == option_field_or_step) or (
            not by_step and s.get("field") == option_field_or_step
        ):
            for opt in s.get("options", []):
                if opt["id"] == option_id:
                    return _t(opt["title"], lang)
    return option_id


def interpolate(text: str, session: dict, script: dict, extra: dict | None = None) -> str:
    cfg = script.get("config", {})
    answers = session["answers"]
    lang = session["language"]
    values = {
        "payout_amount": cfg.get("payout_amount", ""),
        "payout_reduced": cfg.get("payout_reduced", ""),
        "privacy_url": cfg.get("privacy_url", ""),
    }
    # product from M3-1 (may be absent if the beauty branch was skipped)
    product = get_field(answers, "last_purchase.product_raw")
    values["last_product"] = product or "something you buy regularly"
    # 20% price bump for PR1
    band = get_field(answers, "last_purchase.price_band")
    values["price_up_amount"] = script.get("price_up_amounts", {}).get(band, "a bit")
    # Q12 references the most-used quick-commerce app label
    qapp = get_field(answers, "qcom.primary_app")
    values["qcom_primary_app_label"] = (
        _label_for(script, "qcom.primary_app", qapp, lang) if qapp else "that app"
    )
    if extra:
        values.update(extra)

    def repl(m: re.Match) -> str:
        return str(values.get(m.group(1), m.group(0)))

    return re.sub(r"\{(\w+)\}", repl, text)


def resolve_options(step: dict, session: dict, script: dict) -> list[dict]:
    """Return the list of {id, title} options to show for a step, in order."""
    lang = session["language"]
    answers = session["answers"]
    out: list[dict] = []

    if "options_from" in step:
        src_field = step["options_from"]
        done = None
        # find the source step's done_option so we never offer "That's all"
        for s in script["steps"]:
            if s.get("field") == src_field:
                done = s.get("done_option")
        for oid in (get_field(answers, src_field) or []):
            if oid == done:
                continue
            out.append({"id": oid, "title": _label_for(script, src_field, oid, lang)})
    elif "options_from_step" in step:
        src = _step(script, step["options_from_step"])
        out = [{"id": o["id"], "title": _t(o["title"], lang)} for o in src["options"]]
    else:
        out = [{"id": o["id"], "title": _t(o["title"], lang)} for o in step.get("options", [])]

    for extra in step.get("options_extra", []):
        out.append({"id": extra["id"], "title": _t(extra["title"], lang)})

    if "options_exclude" in step:
        drop = get_field(answers, step["options_exclude"])
        out = [o for o in out if o["id"] != drop]

    return out


# --------------------------------------------------------------------------- #
# Session lifecycle
# --------------------------------------------------------------------------- #
def new_session(script: dict, respondent_id: str, now: str) -> dict:
    return {
        "respondent_id": respondent_id,
        "script_version": script.get("version", "v1"),
        "language": "en",
        "status": "active",          # active | paused | completed | opted_out | ended | stopped | deleted
        "current": script["_order"][0],
        "answers": {},
        "consent": {},
        "payout": {},
        "loop": None,                # {"chosen": [...], "field": ...} for list_loop
        "foreach": None,             # {"items": [...], "pos": int, "field": ...}
        "reask": 0,
        "asked_count": 0,
        "do_not_contact": False,
        "delete_requested": False,
        "timings": [],               # seconds per tapped answer (speeding check)
        "last_sent_at": None,
        "lang_switch_return": None,
        "started_at": now,
        "updated_at": now,
        "completed_at": None,
        "flags": [],
    }


def is_terminal(session: dict) -> bool:
    return session["status"] in {"completed", "opted_out", "ended", "stopped", "deleted"}


# --------------------------------------------------------------------------- #
# Message building
# --------------------------------------------------------------------------- #
def _close(script: dict, close_id: str, session: dict) -> dict:
    body = interpolate(_t(script["closes"][close_id], session["language"]), session, script)
    return {"type": "text", "body": body, "step": None, "closing": True}


def _progress(session: dict, script: dict) -> str | None:
    total = script.get("progress_total")
    n = session["asked_count"]
    if total and n and n % 10 == 0:
        return f"Question {n} of {total}"
    return None


def render_step(session: dict, script: dict, extra: dict | None = None) -> dict:
    """Render the current step as one outgoing message (pure)."""
    step = _step(script, session["current"])
    lang = session["language"]
    body = interpolate(_t(step["text"], lang), session, script, extra)
    msg: dict = {"type": "text", "body": body, "step": step["id"]}

    stype = step["type"]
    if stype == "buttons":
        msg["type"] = "buttons"
        msg["options"] = resolve_options(step, session, script)
    elif stype in ("list", "list_foreach"):
        msg["type"] = "list"
        msg["list_button"] = "Choose"
        msg["options"] = resolve_options(step, session, script)
    elif stype == "list_loop":
        msg["type"] = "list"
        msg["list_button"] = "Choose"
        chosen = (session.get("loop") or {}).get("chosen", [])
        msg["options"] = [o for o in resolve_options(step, session, script)
                          if o["id"] not in chosen]
    # text / voice: plain prompt
    footer = _progress(session, script)
    if footer:
        msg["footer"] = footer
    return msg


# --------------------------------------------------------------------------- #
# Advancing
# --------------------------------------------------------------------------- #
def _advance(session: dict, script: dict, out: list[dict], now: str) -> None:
    """Move `current` past the step just answered to the next presentable step,
    rendering info steps as we pass them and stopping on the next question or on
    a completing step."""
    order = script["_order"]
    idx = order.index(session["current"])
    while True:
        idx += 1
        if idx >= len(order):
            session["status"] = "completed"
            session["completed_at"] = now
            return
        step = order[idx]
        s = _step(script, step)
        if not s.get("standalone", True):
            continue                      # C2a: only shown via read_more
        if not eval_when(s.get("when"), session["answers"]):
            continue                      # branch skip
        session["current"] = step
        session["reask"] = 0
        session["loop"] = None
        session["foreach"] = None
        if s["type"] == "info":
            out.append({"type": "text", "body":
                        interpolate(_t(s["text"], session["language"]), session, script),
                        "step": step})
            if s.get("completes"):
                session["status"] = "completed"
                session["completed_at"] = now
                return
            continue                      # info auto-advances to the next question
        if s["type"] == "video":
            media = (script.get("config") or {}).get(s.get("media_id_from", ""), "")
            if media:                     # skip silently until a media id is configured
                out.append({"type": "video", "media_id": media,
                            "body": interpolate(_t(s["text"], session["language"]), session, script),
                            "step": step})
            continue                      # video auto-advances to the next question
        if s["type"] == "list_foreach":
            items = [i for i in (get_field(session["answers"], s["foreach"]) or [])]
            if not items:
                continue                  # nothing to iterate -> skip the module-2 freq step
            session["foreach"] = {"items": items, "pos": 0, "field": s["field"]}
        out.append(render_step(session, script, _foreach_extra(session, script)))
        session["last_sent_at"] = now
        return


def _foreach_extra(session: dict, script: dict) -> dict | None:
    fe = session.get("foreach")
    if not fe:
        return None
    item = fe["items"][fe["pos"]]
    step = _step(script, session["current"])
    label = _label_for(script, step["foreach"], item, session["language"])
    return {"item_label": label}


# --------------------------------------------------------------------------- #
# Answer matching
# --------------------------------------------------------------------------- #
def _normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def match_option(incoming: str, options: list[dict]) -> str | None:
    """Map an incoming reply to one option id. Interactive taps arrive as the
    option id; typed answers are matched by number, exact text, or a unique
    prefix. Ambiguous or unknown -> None (caller re-asks)."""
    raw = incoming.strip()
    ids = {o["id"] for o in options}
    if raw in ids:                                  # interactive button/list reply
        return raw
    norm = _normalize(raw)
    if norm.isdigit():                              # "3" -> 3rd option
        i = int(norm) - 1
        if 0 <= i < len(options):
            return options[i]["id"]
    for o in options:                               # exact (case-insensitive) title
        if _normalize(o["title"]) == norm:
            return o["id"]
    if norm.replace("_", " ") in {i.replace("_", " ") for i in ids}:
        for i in ids:
            if i.replace("_", " ") == norm.replace("_", " "):
                return i
    prefixes = [o for o in options if _normalize(o["title"]).startswith(norm) and norm]
    if len(prefixes) == 1:
        return prefixes[0]["id"]
    return None


_PINCODE = re.compile(r"^\d{6}$")
_UPI = re.compile(r"^[\w.\-]{2,}@[a-zA-Z][a-zA-Z0-9]{1,}$")


def validate_text(kind: str | None, text: str) -> bool:
    if kind == "pincode":
        return bool(_PINCODE.match(text.strip()))
    if kind == "upi":
        return bool(_UPI.match(text.strip()))
    return True


# --------------------------------------------------------------------------- #
# Storing a resolved answer
# --------------------------------------------------------------------------- #
def _store_answer(session: dict, step: dict, value: Any, script: dict, now: str) -> None:
    session["asked_count"] += 1
    if step.get("payout"):
        key = step["field"].split(".")[-1]
        key = key[len("payout_"):] if key.startswith("payout_") else key
        session["payout"][key] = value  # e.g. payout_upi -> payout["upi"]
        return
    if step.get("sets_language"):
        session["language"] = value
        session["answers"]["language"] = value
        return
    if step.get("consent"):
        session["consent"] = {"version": "v1", "at": now, "language": session["language"]}
        session["answers"][step["field"]] = value
        return
    if step["field"] == "consent_recontact":
        session["consent"]["recontact"] = (value == "yes")
        return
    set_field(session["answers"], step["field"], value)


def _record_timing(session: dict, now: str) -> None:
    prev = session.get("last_sent_at")
    if isinstance(prev, (int, float)) and isinstance(now, (int, float)):
        session["timings"].append(float(now) - float(prev))


# --------------------------------------------------------------------------- #
# Keyword handling
# --------------------------------------------------------------------------- #
def _handle_keyword(session: dict, word: str, script: dict, now: str) -> list[dict] | None:
    if word == "STOP":
        session["status"] = "stopped"
        session["do_not_contact"] = True
        return [_close(script, "stopped", session)]
    if word == "DELETE":
        session["status"] = "deleted"
        session["delete_requested"] = True
        return [_close(script, "deleted", session)]
    if word == "START":
        if session["status"] == "stopped":
            session["status"] = "active"
            session["do_not_contact"] = False
            return [render_step(session, script, _foreach_extra(session, script))]
        return None
    if is_terminal(session):
        return None  # PAUSE/HELP/SKIP/LANGUAGE have no effect once the chat has ended
    if word == "PAUSE":
        session["status"] = "paused"
        return [{"type": "text",
                 "body": "Saved. We'll send a reminder so you can finish within 24 hours. "
                         "Reply anytime to continue.", "step": None}]
    if word == "HELP":
        out = [_close(script, "help", session)]
        out.append(render_step(session, script, _foreach_extra(session, script)))
        return out
    if word == "LANGUAGE":
        session["lang_switch_return"] = session["current"]
        session["current"] = "C1"
        session["reask"] = 0
        return [render_step(session, script)]
    if word == "SKIP":
        step = _step(script, session["current"])
        if step["id"] in NO_SKIP:
            out = [{"type": "text", "body": "We need this one to continue.", "step": None}]
            out.append(render_step(session, script, _foreach_extra(session, script)))
            return out
        _store_answer(session, step, "skipped", script, now)
        out: list[dict] = []
        _advance(session, script, out, now)
        return out
    return None


# --------------------------------------------------------------------------- #
# Main entry point
# --------------------------------------------------------------------------- #
def first_message(session: dict, script: dict, now: str) -> list[dict]:
    """The opening message(s). Current starts on C0 (the invite template)."""
    session["last_sent_at"] = now
    return [render_step(session, script)]


def handle(session: dict, incoming: Any, script: dict, now: str) -> list[dict]:
    """Process one incoming reply. Mutates `session`, returns messages to send."""
    session["updated_at"] = now
    is_audio = isinstance(incoming, dict) and incoming.get("audio")
    text = "" if is_audio else str(incoming)

    # 1) keywords always win (whole-message, case-insensitive)
    word = _normalize(text).upper()
    if word in KEYWORDS and not is_audio:
        res = _handle_keyword(session, word, script, now)
        if res is not None:
            return res

    if is_terminal(session) or session["status"] == "paused":
        if session["status"] == "paused":
            session["status"] = "active"  # any reply resumes
        else:
            return []

    step = _step(script, session["current"])
    stype = step["type"]
    out: list[dict] = []

    # 2) answer the current step by type
    if stype in ("buttons", "list"):
        opts = resolve_options(step, session, script)
        oid = match_option(text, opts)
        if oid is None:
            return _reask(session, script, step, now)
        _record_timing(session, now)
        _store_answer(session, step, oid, script, now)
        action = (step.get("on") or {}).get(oid)
        term = _apply_action(session, script, action, now)
        if term is not None:
            return term
        if session.get("lang_switch_return") and step["id"] == "C1":
            session["current"] = session.pop("lang_switch_return")
            session["lang_switch_return"] = None
            return [render_step(session, script, _foreach_extra(session, script))]
        _advance(session, script, out, now)
        return out

    if stype == "list_loop":
        return _handle_loop(session, script, step, text, now)

    if stype == "list_foreach":
        return _handle_foreach(session, script, step, text, now)

    if stype in ("text", "voice"):
        if is_audio:
            value = {"audio": incoming.get("audio"), "duration_s": incoming.get("duration_s")}
        else:
            if not validate_text(step.get("validate"), text):
                return _reask(session, script, step, now,
                              note="That doesn't look right — please check and resend.")
            value = text
        _store_answer(session, step, value, script, now)
        _advance(session, script, out, now)
        return out

    raise ValueError(f"unknown step type: {stype}")


def _apply_action(session: dict, script: dict, action: dict | None, now: str) -> list[dict] | None:
    if not action:
        return None
    if action.get("stop"):
        session["status"] = "stopped"
        session["do_not_contact"] = True
        return [_close(script, "stopped", session)]
    if "end" in action:
        close_id = action["end"]
        session["status"] = "opted_out" if close_id == "opt_out" else "ended"
        return [_close(script, close_id, session)]
    if "show" in action:  # C2 read_more -> show privacy notice, then re-ask C2
        shown = _step(script, action["show"])
        out = [{"type": "text",
                "body": interpolate(_t(shown["text"], session["language"]), session, script),
                "step": shown["id"]}]
        # undo the consent store done by _store_answer: we are not advancing
        session["asked_count"] -= 1
        session["consent"] = {}
        session["answers"].pop("consent_choice", None)
        out.append(render_step(session, script))
        return out
    return None


def _reask(session: dict, script: dict, step: dict, now: str, note: str | None = None) -> list[dict]:
    """One gentle re-ask; after that, store missing and move on (agent rule 4)."""
    if session["reask"] >= 1:
        session["reask"] = 0
        if step["type"] == "list_loop":
            _finalize_loop(session, step)
        else:
            _store_answer(session, step, "missing", script, now)
        out: list[dict] = []
        _advance(session, script, out, now)
        return out
    session["reask"] += 1
    msg = note or "Sorry, I didn't catch that. Please tap one of the options."
    out = [{"type": "text", "body": msg, "step": None}]
    out.append(render_step(session, script, _foreach_extra(session, script)))
    session["last_sent_at"] = now
    return out


# --------------------------------------------------------------------------- #
# Multi-select loop (list_loop)
# --------------------------------------------------------------------------- #
def _finalize_loop(session: dict, step: dict) -> None:
    chosen = (session.get("loop") or {}).get("chosen", [])
    set_field(session["answers"], step["field"], chosen)
    session["asked_count"] += 1
    session["loop"] = None


def _handle_loop(session: dict, script: dict, step: dict, text: str, now: str) -> list[dict]:
    if session.get("loop") is None:
        session["loop"] = {"chosen": [], "field": step["field"]}
    chosen = session["loop"]["chosen"]
    remaining = [o for o in resolve_options(step, session, script) if o["id"] not in chosen]
    oid = match_option(text, remaining)
    if oid is None:
        return _reask(session, script, step, now)
    session["reask"] = 0
    if oid == step.get("done_option"):
        _finalize_loop(session, step)
        out: list[dict] = []
        _advance(session, script, out, now)
        return out
    chosen.append(oid)
    # re-send the list without the chosen option (one tap per message)
    msg = render_step(session, script)
    session["last_sent_at"] = now
    return [msg]


# --------------------------------------------------------------------------- #
# Per-item loop (list_foreach, e.g. "how often from <each channel>")
# --------------------------------------------------------------------------- #
def _handle_foreach(session: dict, script: dict, step: dict, text: str, now: str) -> list[dict]:
    fe = session["foreach"]
    item = fe["items"][fe["pos"]]
    opts = resolve_options(step, session, script)
    oid = match_option(text, opts)
    if oid is None:
        return _reask(session, script, step, now)
    session["reask"] = 0
    _record_timing(session, now)
    freq = session["answers"]
    cur = get_field(freq, fe["field"]) or {}
    cur[item] = oid
    set_field(freq, fe["field"], cur)
    fe["pos"] += 1
    if fe["pos"] >= len(fe["items"]):
        session["asked_count"] += 1
        out: list[dict] = []
        _advance(session, script, out, now)
        return out
    msg = render_step(session, script, _foreach_extra(session, script))
    session["last_sent_at"] = now
    return [msg]
