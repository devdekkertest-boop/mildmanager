"""Camada de persistência em SQLite.

Todas as configurações, advertências, punições e tickets ficam aqui.
O banco é criado automaticamente na primeira execução e sobrevive a
reinicializações (desde que o arquivo fique em armazenamento persistente).
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import DEFAULT_SETTINGS

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS warnings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    reason       TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_warnings_user ON warnings (guild_id, user_id);

CREATE TABLE IF NOT EXISTS punishments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    moderator_id INTEGER,
    kind         TEXT NOT NULL,
    reason       TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_punishments_user ON punishments (guild_id, user_id);

CREATE TABLE IF NOT EXISTS tickets (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id        INTEGER NOT NULL,
    channel_id      INTEGER NOT NULL UNIQUE,
    user_id         INTEGER NOT NULL,
    subject         TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'open',
    claimed_by      INTEGER,
    created_at      TEXT NOT NULL,
    closed_by       INTEGER,
    closed_at       TEXT,
    transcript_path TEXT
);
CREATE INDEX IF NOT EXISTS idx_tickets_user ON tickets (guild_id, user_id, status);
"""


def utcnow() -> str:
    """Data e hora atuais em ISO 8601 (UTC)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Acesso ao SQLite protegido por lock (seguro entre threads)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ─────────────────────────── Configurações ───────────────────────────
    def get_setting(self, key: str, default: str | None = None) -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
        if row is not None:
            return row["value"]
        if default is not None:
            return default
        return DEFAULT_SETTINGS.get(key, "")

    def get_int(self, key: str, default: int = 0) -> int:
        raw = self.get_setting(key, "")
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default

    def set_setting(self, key: str, value: Any) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            self._conn.commit()

    def all_settings(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
        data = dict(DEFAULT_SETTINGS)
        data.update({r["key"]: r["value"] for r in rows})
        return data

    # ─────────────────────────── Advertências ───────────────────────────
    def add_warning(self, guild_id: int, user_id: int, moderator_id: int, reason: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO warnings (guild_id, user_id, moderator_id, reason, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (guild_id, user_id, moderator_id, reason, utcnow()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_warnings(self, guild_id: int, user_id: int) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM warnings WHERE guild_id = ? AND user_id = ? "
                "ORDER BY id DESC",
                (guild_id, user_id),
            ).fetchall()

    def count_warnings(self, guild_id: int, user_id: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM warnings WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
        return int(row["n"])

    def clear_warnings(self, guild_id: int, user_id: int) -> int:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM warnings WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            )
            self._conn.commit()
            return int(cur.rowcount)

    # ─────────────────────────── Punições ───────────────────────────
    def add_punishment(
        self,
        guild_id: int,
        user_id: int,
        moderator_id: int | None,
        kind: str,
        reason: str,
    ) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO punishments (guild_id, user_id, moderator_id, kind, reason, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (guild_id, user_id, moderator_id, kind, reason, utcnow()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def count_punishments(self, guild_id: int, user_id: int | None = None) -> int:
        with self._lock:
            if user_id is None:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM punishments WHERE guild_id = ?",
                    (guild_id,),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM punishments WHERE guild_id = ? AND user_id = ?",
                    (guild_id, user_id),
                ).fetchone()
        return int(row["n"])

    # ─────────────────────────── Tickets ───────────────────────────
    def create_ticket(self, guild_id: int, channel_id: int, user_id: int, subject: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO tickets (guild_id, channel_id, user_id, subject, status, created_at) "
                "VALUES (?, ?, ?, ?, 'open', ?)",
                (guild_id, channel_id, user_id, subject, utcnow()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_ticket(self, ticket_id: int) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
            ).fetchone()

    def get_ticket_by_channel(self, channel_id: int) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM tickets WHERE channel_id = ?", (channel_id,)
            ).fetchone()

    def get_open_ticket_for_user(self, guild_id: int, user_id: int) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM tickets WHERE guild_id = ? AND user_id = ? AND status = 'open' "
                "ORDER BY id DESC LIMIT 1",
                (guild_id, user_id),
            ).fetchone()

    def claim_ticket(self, ticket_id: int, staff_id: int | None) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE tickets SET claimed_by = ? WHERE id = ?", (staff_id, ticket_id)
            )
            self._conn.commit()

    def close_ticket(self, ticket_id: int, closed_by: int, transcript_path: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE tickets SET status = 'closed', closed_by = ?, closed_at = ?, "
                "transcript_path = ? WHERE id = ?",
                (closed_by, utcnow(), transcript_path, ticket_id),
            )
            self._conn.commit()

    def count_open_tickets(self, guild_id: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM tickets WHERE guild_id = ? AND status = 'open'",
                (guild_id,),
            ).fetchone()
        return int(row["n"])

    def list_tickets(self, guild_id: int, limit: int = 10) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM tickets WHERE guild_id = ? ORDER BY id DESC LIMIT ?",
                (guild_id, limit),
            ).fetchall()

    def stats(self) -> dict[str, int]:
        with self._lock:
            def one(sql: str) -> int:
                return int(self._conn.execute(sql).fetchone()[0])

            return {
                "warnings": one("SELECT COUNT(*) FROM warnings"),
                "punishments": one("SELECT COUNT(*) FROM punishments"),
                "tickets": one("SELECT COUNT(*) FROM tickets"),
                "tickets_open": one("SELECT COUNT(*) FROM tickets WHERE status = 'open'"),
                "settings": one("SELECT COUNT(*) FROM settings"),
            }
