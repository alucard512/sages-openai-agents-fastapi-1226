#!/usr/bin/env python3

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

DEFAULT_DB_PATH = Path(__file__).parent / "data" / "app.db"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


# Tabele agent_sessions / agent_messages tworzy SDK (SQLiteSession) w tym samym pliku.
# Tabele ck_* to magazyn wątków wersji ChatKit (chatkit_app/store.py).
# Tabele mcp_* to tokeny, audyt i dane OAuth serwera MCP (shop_mcp/).
SCHEMA = """
CREATE TABLE IF NOT EXISTS auth_sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_prefs (
    user_id INTEGER PRIMARY KEY,
    lang TEXT, tone TEXT, verbosity TEXT, notify_channel TEXT
);
CREATE TABLE IF NOT EXISTS chats (
    chat_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chats_user ON chats (user_id, updated_at);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages (chat_id);
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    text, tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS chat_state (
    chat_id TEXT PRIMARY KEY,
    facts_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    order_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL,
    assignee_id INTEGER,
    recommendation_json TEXT,
    decision_reason TEXT,
    refunded REAL NOT NULL DEFAULT 0,
    source_chat_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claim_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_claim ON claim_events (claim_id);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    claim_id TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    delivered_at TEXT
);
CREATE TABLE IF NOT EXISTS ck_threads (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL,
    title TEXT,
    status_json TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ck_threads_user ON ck_threads (user_id, seq);
CREATE TABLE IF NOT EXISTS ck_items (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    thread_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ck_items_thread ON ck_items (thread_id, seq);
CREATE VIRTUAL TABLE IF NOT EXISTS ck_items_fts USING fts5(
    text, tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS mcp_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    prefix TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    client_id TEXT,
    scopes TEXT NOT NULL DEFAULT 'shop',
    name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    last_used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_mcp_tokens_user ON mcp_tokens (user_id);
CREATE TABLE IF NOT EXISTS mcp_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    tool TEXT NOT NULL,
    ok INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mcp_oauth_clients (
    client_id TEXT PRIMARY KEY,
    client_info_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mcp_oauth_requests (
    req_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    params_json TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mcp_oauth_codes (
    code_hash TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    params_json TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);
"""


class Database:
    """Cienka warstwa nad sqlite3: jedno krótkie połączenie na operację (bezpieczne dla wielu wątków)."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init(self) -> None:
        """Idempotentnie tworzy schemat i dane startowe."""
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            # WAL: czytelnicy nie blokują zapisu (SDK i nasze tabele w jednym pliku).
            conn.execute("PRAGMA journal_mode = WAL")
        finally:
            conn.close()
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            self._seed(conn)

    @staticmethod
    def _seed(conn: sqlite3.Connection) -> None:
        if conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]:
            return
        ts = now()
        # R-1 z lab 02: reklamacja po rekomendacji LLM czeka na człowieka - kolejka pracownika niepusta od startu.
        recommendation = {
            "recommendation": "accept",
            "reasoning": "Reklamacja w okresie rękojmi, opis wady wiarygodny.",
            "flags": [],
        }
        conn.execute(
            "INSERT INTO claims (claim_id, user_id, order_id, kind, reason, status, recommendation_json,"
            " created_at, updated_at) VALUES ('R-1', 2, 1004, 'reklamacja', 'mysz przestała działać',"
            " 'awaiting_human_review', ?, ?, ?)",
            (json.dumps(recommendation, ensure_ascii=False), ts, ts),
        )
        conn.executemany(
            "INSERT INTO claim_events (claim_id, from_status, to_status, actor, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("R-1", None, "received", "user:2", "zgłoszenie przyjęte", ts),
                ("R-1", "received", "awaiting_human_review", "agent:reviewer", "rekomendacja: accept", ts),
            ],
        )


def get_db_path() -> Path:
    return Path(os.environ.get("DB_PATH") or DEFAULT_DB_PATH)
