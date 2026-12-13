# ACTA WhatsApp Agent — v1

A small Python service that runs the ACTA consumer-shopping questionnaire over
WhatsApp (Meta Cloud API), walks each person through the script in `script.yaml`,
and saves every answer as the JSON record the Orbit twin builder ingests.

It is a **scripted survey state machine**, not a free-form chatbot: it asks the
fixed questions in a fixed order so answers are clean and comparable. The LLM is
deliberately **not** in v1 (see assumptions below).

Built following the [Karpathy guidelines](../): assumptions stated before code,
the least code that works, surgical changes, and a check that proves each step.

## Files

| File | Job |
|------|-----|
| `script.yaml` | Every question, option, branch, limit and translation. The only place questions live. |
| `engine.py`   | Pure state machine: `(session, reply) -> (session, messages)`. No network/DB/clock. |
| `whatsapp.py` | Meta Cloud API glue: message ↔ payload, webhook parsing, signature, media download. |
| `store.py`    | Sessions, consent, audio, and the **restricted** contact/UPI table. SQLite or Postgres. |
| `quality.py`  | Attention, speeding, straight-lining, short-voice, consistency, duplicate flags. |
| `export.py`   | Daily JSON records + payout CSV (excludes flagged/failed). |
| `app.py`      | FastAPI webhook (verify handshake + receive). Thin — all logic is in `engine.py`. |
| `simulate.py` | Runs the whole survey in the terminal, no WhatsApp number needed. |
| `schema.json` | JSON Schema for the output record (page 21 of the questionnaire). |
| `tests/`      | One suite per piece; each is a check from the build plan, not a judgement call. |

## Quick start

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

pytest                         # full suite (46 tests)
python simulate.py --show-record   # run the survey in the terminal
```

`simulate.py`: answer with the option number, its id, or the text. For the
voice question type `/voice 45` to simulate a 45-second note. Keywords (STOP,
DELETE, SKIP, PAUSE, HELP, LANGUAGE) work exactly as on WhatsApp.

## Running against WhatsApp

Set these and run the webhook with `uvicorn app:app`:

| Env var | Meaning |
|---------|---------|
| `WHATSAPP_TOKEN` | Cloud API access token |
| `WHATSAPP_PHONE_ID` | WhatsApp phone-number id |
| `WHATSAPP_VERIFY_TOKEN` | token you set on the webhook subscription |
| `WHATSAPP_APP_SECRET` | app secret, for request-signature checks |
| `DATABASE_URL` | `sqlite:///acta.db` (default) or `postgres://…` |
| `MEDIA_DIR` | where downloaded voice notes are stored |

The invite (C0) and resume reminders must be **approved templates** in Meta
Business Manager (the business starts the chat; everything after the reply runs
inside the 24-hour window).

## Assumptions (challenge these before relying on v1)

- **A1** The questionnaire is final for v1; only `script.yaml` changes, never code.
- **A3** English ships complete. **Hindi and Assamese are not machine-translated** —
  add them as human-translated text in `script.yaml` (one `text:` and `title:`
  entry per language), then list the language in `languages:`. `test_script.py`
  then enforces that every question and label exists in every declared language.
- **A4** Typed answers are mapped by simple rules only (option number, exact or
  near-exact text); anything else gets one re-ask, then is stored as `missing`.
- **A5** Voice notes are stored as audio; transcription is a later batch job.
- **A6** UPI payouts are made by a person from the daily CSV, after quality review.

## Open questions — set before launch

These are config placeholders in `script.yaml` (`config:`), not blockers:

- [ ] `payout_amount` / `payout_reduced` — rupee amounts (blocks the invite template text).
- [ ] `privacy_url` — the privacy notice shown at C2a.
- [ ] Who owns the Meta Business account and the WhatsApp number.

## What is intentionally NOT in v1

LLM answer-mapping, runtime translation, live voice transcription, automated UPI
payouts, an admin dashboard, queue workers, and multi-survey support — each has a
trigger in the build plan and is left out until real usage asks for it.

## Build-plan status

Done and verified here (software foundation, `pytest` green):

- [x] 1 `script.yaml` from the questionnaire — `test_script.py`
- [x] 2 `engine.py` pure state machine + branches — `test_engine.py`
- [x] 3 Keywords STOP/DELETE/SKIP/PAUSE/HELP/LANGUAGE — `test_engine.py`
- [x] 4 `simulate.py` terminal runner
- [x] 5 `store.py` SQLite + Postgres, resume across restart — `test_app.py`
- [x] 6 `app.py` webhook + `whatsapp.py` sender — `test_app.py`
- [x] 8 Voice-note download/storage/delete — `store.py`, `app.py`
- [x] 9 `quality.py` flags — `test_quality.py`
- [x] 10 `export.py` records + payout list — `test_export.py`

Need external resources (not doable from code alone):

- [ ] 7 Connect a Meta **test number** and run on real Android/iPhone handsets.
- [ ] 11 Add human-translated Hindi and Assamese text to `script.yaml`.
- [ ] 12 Pilot with 20 real people (the v1 definition of done).
