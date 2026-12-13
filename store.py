"""Persistence: sessions, answers, consent, audio, and the restricted contact table.

Same code runs on SQLite locally and Postgres in production — the only
difference is the connection and the parameter placeholder. Research data
(the session) is keyed by a random respondent_id and carries no phone or UPI;
those live in the access-restricted `contacts` table, linked only by that id
(questionnaire doc, page 18 / 20).
"""

from __future__ import annotations

import json
import os
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    respondent_id  TEXT PRIMARY KEY,
    language       TEXT,
    status         TEXT,
    script_version TEXT,
    started_at     TEXT,
    updated_at     TEXT,
    completed_at   TEXT,
    session_json   TEXT
);
CREATE TABLE IF NOT EXISTS contacts (
    respondent_id  TEXT PRIMARY KEY,
    wa_phone       TEXT,
    upi_id         TEXT,
    recontact      INTEGER,
    do_not_contact INTEGER
);
CREATE TABLE IF NOT EXISTS consent_log (
    respondent_id TEXT,
    version       TEXT,
    agreed_at     TEXT,
    language      TEXT
);
CREATE TABLE IF NOT EXISTS audio (
    respondent_id TEXT,
    step_id       TEXT,
    path          TEXT,
    duration_s    REAL,
    received_at   TEXT
);
CREATE TABLE IF NOT EXISTS opt_outs (
    wa_phone TEXT PRIMARY KEY,
    at       TEXT
);
"""


class Store:
    def __init__(self, dsn: str = "sqlite:///acta.db"):
        self.dsn = dsn
        self.is_pg = dsn.startswith("postgres")
        if self.is_pg:
            import psycopg  # lazy: only needed in production
            self.conn = psycopg.connect(dsn)
        else:
            import sqlite3
            path = dsn.replace("sqlite:///", "") or ":memory:"
            self.conn = sqlite3.connect(path)
        self._init_schema()

    # -- helpers ----------------------------------------------------------- #
    def _q(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.is_pg else sql

    def _exec(self, sql: str, params: tuple = ()):  # one statement
        cur = self.conn.cursor()
        cur.execute(self._q(sql), params)
        return cur

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        for stmt in _SCHEMA.strip().split(";"):
            if stmt.strip():
                cur.execute(stmt)
        self.conn.commit()

    # -- sessions ---------------------------------------------------------- #
    def save_session(self, session: dict, wa_phone: str | None = None) -> None:
        rid = session["respondent_id"]
        self._exec(
            "INSERT INTO sessions (respondent_id, language, status, script_version, "
            "started_at, updated_at, completed_at, session_json) VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(respondent_id) DO UPDATE SET language=excluded.language, "
            "status=excluded.status, updated_at=excluded.updated_at, "
            "completed_at=excluded.completed_at, session_json=excluded.session_json",
            (rid, session["language"], session["status"], session["script_version"],
             session["started_at"], session["updated_at"], session.get("completed_at"),
             json.dumps(session)),
        )
        # restricted contact row
        upi = session.get("payout", {}).get("upi")
        recontact = 1 if session.get("consent", {}).get("recontact") else 0
        dnc = 1 if session.get("do_not_contact") else 0
        if wa_phone or upi or dnc or recontact:
            self._exec(
                "INSERT INTO contacts (respondent_id, wa_phone, upi_id, recontact, do_not_contact) "
                "VALUES (?,?,?,?,?) ON CONFLICT(respondent_id) DO UPDATE SET "
                "wa_phone=COALESCE(excluded.wa_phone, contacts.wa_phone), "
                "upi_id=COALESCE(excluded.upi_id, contacts.upi_id), "
                "recontact=excluded.recontact, do_not_contact=excluded.do_not_contact",
                (rid, wa_phone, upi, recontact, dnc),
            )
        c = session.get("consent")
        if c and c.get("version"):
            existing = self._exec(
                "SELECT 1 FROM consent_log WHERE respondent_id=? AND version=?",
                (rid, c["version"]),
            ).fetchone()
            if not existing:
                self._exec(
                    "INSERT INTO consent_log (respondent_id, version, agreed_at, language) "
                    "VALUES (?,?,?,?)", (rid, c["version"], c.get("at"), c.get("language")),
                )
        if session.get("do_not_contact") and wa_phone:
            self.mark_opt_out(wa_phone, session["updated_at"])
        self.conn.commit()

    def load_session(self, respondent_id: str) -> dict | None:
        row = self._exec(
            "SELECT session_json FROM sessions WHERE respondent_id=?", (respondent_id,)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def load_by_phone(self, wa_phone: str) -> dict | None:
        row = self._exec(
            "SELECT respondent_id FROM contacts WHERE wa_phone=?", (wa_phone,)
        ).fetchone()
        return self.load_session(row[0]) if row else None

    def completed_sessions(self) -> list[dict]:
        rows = self._exec(
            "SELECT session_json FROM sessions WHERE status=?", ("completed",)
        ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def upi_for(self, respondent_id: str) -> str | None:
        row = self._exec(
            "SELECT upi_id FROM contacts WHERE respondent_id=?", (respondent_id,)
        ).fetchone()
        return row[0] if row else None

    # -- audio ------------------------------------------------------------- #
    def add_audio(self, respondent_id: str, step_id: str, path: str,
                  duration_s: float | None, received_at: str) -> None:
        self._exec(
            "INSERT INTO audio (respondent_id, step_id, path, duration_s, received_at) "
            "VALUES (?,?,?,?,?)", (respondent_id, step_id, path, duration_s, received_at),
        )
        self.conn.commit()

    def audio_paths(self, respondent_id: str) -> list[str]:
        rows = self._exec(
            "SELECT path FROM audio WHERE respondent_id=?", (respondent_id,)
        ).fetchall()
        return [r[0] for r in rows]

    # -- opt-out / do-not-contact ----------------------------------------- #
    def mark_opt_out(self, wa_phone: str, at: str) -> None:
        self._exec(
            "INSERT INTO opt_outs (wa_phone, at) VALUES (?,?) "
            "ON CONFLICT(wa_phone) DO NOTHING", (wa_phone, at),
        )
        self.conn.commit()

    def is_opted_out(self, wa_phone: str) -> bool:
        return self._exec(
            "SELECT 1 FROM opt_outs WHERE wa_phone=?", (wa_phone,)
        ).fetchone() is not None

    # -- deletion (DELETE keyword) ---------------------------------------- #
    def delete_respondent(self, respondent_id: str) -> None:
        for path in self.audio_paths(respondent_id):
            try:
                os.remove(path)
            except OSError:
                pass
        for table in ("sessions", "contacts", "consent_log", "audio"):
            self._exec(f"DELETE FROM {table} WHERE respondent_id=?", (respondent_id,))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
