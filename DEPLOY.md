# Deploying the ACTA WhatsApp Agent (always-on)

This runs the webhook 24/7 so your laptop no longer needs to be on. The WhatsApp
number and the participant QR **do not change** — only the webhook URL (in Meta)
and the database move off your machine.

The app is already production-ready: it reads all config from environment
variables (`config.py`) and uses Postgres automatically when `DATABASE_URL`
starts with `postgres` (`store.py`). A `Dockerfile` makes it portable to any
host; a `Procfile` covers buildpack-style hosts.

---

## What you need before deploying

1. **A permanent access token.** The current `WHATSAPP_TOKEN` is short-lived and
   expires in ~24h–60 days. For always-on, create a **System User token** (never
   expires) in Meta Business Settings → Users → System Users → Add → assign the
   app with `whatsapp_business_messaging` + `whatsapp_business_management` →
   Generate token. Use that as `WHATSAPP_TOKEN`.
2. The other values you already have: `PHONE_NUMBER_ID` (1567149706470685),
   `WABA_ID` (4553046454840977), `APP_SECRET`, `VERIFY_TOKEN`, `GRAPH_API_VERSION` (v23.0).
3. A host account. **Railway is recommended** (always-on, free Postgres plugin,
   no cold-start sleep). Render and Fly.io also work — notes at the bottom.

> Never commit secrets. Set them in the host's dashboard, not in the repo.

---

## Recommended: Railway

1. Go to railway.app → **New Project** → **Deploy from GitHub repo** → pick
   `parshyab/Actaxagent`. Railway detects the `Dockerfile` and builds it.
2. **Add Postgres:** in the project, **New → Database → PostgreSQL**. Railway sets
   a `DATABASE_URL` variable on the service automatically — confirm the web
   service can see it (Variables tab → Reference → `DATABASE_URL`).
3. **Add the secrets** (service → Variables):
   ```
   WHATSAPP_TOKEN   = <your permanent System User token>
   PHONE_NUMBER_ID  = 1567149706470685
   WABA_ID          = 4553046454840977
   APP_SECRET       = <your Meta app secret>
   VERIFY_TOKEN     = <your VERIFY_TOKEN from .env>
   GRAPH_API_VERSION = v23.0
   ```
   (Leave `PORT` alone — Railway injects it; the app reads it.)
4. **Generate a public domain:** service → Settings → Networking → **Generate
   Domain**. You'll get something like `acta-production.up.railway.app`.
5. **Verify it's live:** open `https://<your-domain>/` → should return
   `{"status":"ok","service":"acta-whatsapp-agent"}`.

---

## Point Meta at the new URL (one time)

In the Meta App Dashboard → **WhatsApp → Configuration → Webhook → Edit**:

- **Callback URL:** `https://<your-domain>/webhook`
- **Verify token:** the same `VERIFY_TOKEN` as above
- Click **Verify and save** (Meta calls `GET /webhook`; it must return the challenge).
- Ensure **messages** is subscribed under *Webhook fields*.

That's it — the WABA → app subscription ("ACTA Agent") is already in place. Stop
your laptop's ngrok + uvicorn; the hosted service now receives everything.

Test: scan the QR, send "Hi", and walk the survey. Data lands in the hosted
Postgres.

---

## Known limitation: voice notes

Container filesystems are ephemeral, so voice notes (step V1) saved to
`MEDIA_DIR` are lost on redeploy. The **survey answers in Postgres are durable**;
only the audio files are at risk. Before relying on voice notes in production,
switch `download_media`/`MEDIA_DIR` to object storage (S3, R2, or Railway
volume). Not required for the text/button survey.

---

## Alternatives

- **Render:** New → Web Service → from repo (Docker). Add a Postgres instance,
  set the same env vars, set the health check path to `/`. Note: Render's *free*
  web tier sleeps after 15 min of inactivity (bad for a webhook) — use a paid
  instance (~$7/mo) for always-on.
- **Fly.io:** `fly launch` (detects the Dockerfile), `fly postgres create` then
  `fly postgres attach` (sets `DATABASE_URL`), `fly secrets set WHATSAPP_TOKEN=... APP_SECRET=... VERIFY_TOKEN=...`, `fly deploy`.
- **Any VPS:** `docker build -t acta . && docker run -d -p 80:8000 --env-file .env acta`, behind a reverse proxy with HTTPS.

---

## Local run still works

Nothing here changes local development: without `DATABASE_URL` the app uses
`sqlite:///acta.db`, and `python -m pytest` runs the full suite.
