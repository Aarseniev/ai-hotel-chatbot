"""SQLite storage: conversation history and booking requests."""

import json
import sqlite3
import threading
from datetime import date, datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id          TEXT PRIMARY KEY,          -- 'web:<uuid>' or 'wa:<phone>'
    channel     TEXT NOT NULL,
    history     TEXT NOT NULL DEFAULT '[]',-- Messages API content, JSON
    handoff     INTEGER NOT NULL DEFAULT 0,-- 1 = a human took over
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS booking_requests (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT,
    room_id     TEXT NOT NULL,
    check_in    TEXT NOT NULL,
    check_out   TEXT NOT NULL,
    guests      INTEGER NOT NULL,
    name        TEXT NOT NULL,
    contact     TEXT NOT NULL,
    notes       TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending / confirmed / cancelled
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS handoffs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    reason      TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seen_messages (   -- WhatsApp retries the same webhook
    id          TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    # conversations ------------------------------------------------------
    def history(self, conv_id: str) -> list:
        with self._lock:
            row = self._db.execute("SELECT history FROM conversations WHERE id=?",
                                   (conv_id,)).fetchone()
        return json.loads(row["history"]) if row else []

    def save_history(self, conv_id: str, channel: str, history: list) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO conversations(id, channel, history, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET history=excluded.history, updated_at=excluded.updated_at",
                (conv_id, channel, json.dumps(history, ensure_ascii=False), _now()))

    def is_handed_off(self, conv_id: str) -> bool:
        with self._lock:
            row = self._db.execute("SELECT handoff FROM conversations WHERE id=?",
                                   (conv_id,)).fetchone()
        return bool(row and row["handoff"])

    def add_handoff(self, conv_id: str, channel: str, reason: str) -> int:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO conversations(id, channel, updated_at, handoff) VALUES(?,?,?,1) "
                "ON CONFLICT(id) DO UPDATE SET handoff=1", (conv_id, channel, _now()))
            cur = self._db.execute(
                "INSERT INTO handoffs(conversation_id, reason, created_at) VALUES(?,?,?)",
                (conv_id, reason, _now()))
            return cur.lastrowid

    def release_handoff(self, conv_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE conversations SET handoff=0 WHERE id=?", (conv_id,))

    # booking requests ---------------------------------------------------
    def booked_rooms(self, room_id: str, check_in: date, check_out: date) -> int:
        """Rooms of this type held by pending or confirmed requests overlapping the stay."""
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) AS n FROM booking_requests WHERE room_id=? "
                "AND status IN ('pending','confirmed') AND check_in < ? AND check_out > ?",
                (room_id, check_out.isoformat(), check_in.isoformat())).fetchone()
        return row["n"]

    def add_booking(self, *, conversation_id: str | None, room_id: str, check_in: date,
                    check_out: date, guests: int, name: str, contact: str, notes: str = "") -> int:
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO booking_requests(conversation_id, room_id, check_in, check_out, guests,"
                " name, contact, notes, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (conversation_id, room_id, check_in.isoformat(), check_out.isoformat(), guests,
                 name, contact, notes, _now()))
            return cur.lastrowid

    def bookings(self, status: str | None = None, limit: int = 100) -> list[dict]:
        sql = "SELECT * FROM booking_requests"
        args: tuple = ()
        if status:
            sql += " WHERE status=?"
            args = (status,)
        sql += " ORDER BY id DESC LIMIT ?"
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args + (limit,))]

    def set_booking_status(self, booking_id: int, status: str) -> bool:
        with self._lock, self._db:
            cur = self._db.execute("UPDATE booking_requests SET status=? WHERE id=?",
                                   (status, booking_id))
            return cur.rowcount == 1

    def handoffs(self, limit: int = 100) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(
                "SELECT * FROM handoffs ORDER BY id DESC LIMIT ?", (limit,))]

    # webhook de-duplication ---------------------------------------------
    def first_time_seen(self, message_id: str) -> bool:
        with self._lock, self._db:
            cur = self._db.execute("INSERT OR IGNORE INTO seen_messages(id, created_at) VALUES(?,?)",
                                   (message_id, _now()))
            return cur.rowcount == 1
