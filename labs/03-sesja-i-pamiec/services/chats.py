#!/usr/bin/env python3

import json
import re
import uuid

from db import Database, now
from rbac import Actor

TITLE_MAX = 60


class ChatNotFound(Exception):
    """Czat nie istnieje albo należy do kogoś innego (nie ujawniamy różnicy)."""


def fts_query(text: str) -> str | None:
    """Zamienia zapytanie w naturalnym języku na bezpieczne zapytanie FTS5: słowa >= 3 znaki, prefiksy, OR.

    FTS5 nie ma stemmingu dla polskiego - skracamy słowo o 2 znaki (min. 4), więc "paczce" i "paczka" pasują do "pacz*".
    """
    words = [w.lower() for w in re.findall(r"\w+", text) if len(w) >= 3]
    terms = [f'"{w[: max(4, len(w) - 2)] if len(w) > 4 else w}"*' for w in words]
    return " OR ".join(terms) or None


class ChatService:
    """Lista czatów, kopia tekstów do wyszukiwania (FTS5) i fakty z rozmowy. Elementy dla modelu trzyma SQLiteSession."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # --- czaty ---
    def create(self, user_id: int) -> dict:
        chat_id, ts = uuid.uuid4().hex[:12], now()
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO chats (chat_id, user_id, title, created_at, updated_at) VALUES (?, ?, '', ?, ?)",
                (chat_id, user_id, ts, ts),
            )
        return self.get(chat_id, user_id)

    def get(self, chat_id: str, user_id: int) -> dict:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT chat_id, user_id, title, created_at, updated_at FROM chats WHERE chat_id = ? AND user_id = ?",
                (chat_id, user_id),
            ).fetchone()
        if row is None:
            raise ChatNotFound(chat_id)
        return dict(row)

    def list_chats(self, user_id: int, limit: int = 50, offset: int = 0) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT chat_id, user_id, title, created_at, updated_at FROM chats WHERE user_id = ?"
                " ORDER BY updated_at DESC, rowid DESC LIMIT ? OFFSET ?",
                (user_id, max(1, min(limit, 100)), max(0, offset)),
            ).fetchall()
        return [dict(r) for r in rows]

    def record_turn(self, chat_id: str, user_id: int, user_text: str, assistant_text: str) -> None:
        """Po udanej turze: tytuł z pierwszej wiadomości (D19), kopia tekstów do FTS, updated_at."""
        ts = now()
        with self.db.connect() as conn:
            for role, text in (("user", user_text), ("assistant", assistant_text)):
                if not text:
                    continue
                cur = conn.execute(
                    "INSERT INTO messages (chat_id, user_id, role, text, created_at) VALUES (?, ?, ?, ?, ?)",
                    (chat_id, user_id, role, text, ts),
                )
                conn.execute("INSERT INTO messages_fts (rowid, text) VALUES (?, ?)", (cur.lastrowid, text))
            title = user_text.strip().replace("\n", " ")
            title = title if len(title) <= TITLE_MAX else title[: TITLE_MAX - 1] + "…"
            conn.execute(
                "UPDATE chats SET updated_at = ?, title = CASE WHEN title = '' THEN ? ELSE title END WHERE chat_id = ?",
                (ts, title, chat_id),
            )

    # --- wyszukiwanie rozmów (D13) ---
    def search(
        self, actor: Actor, query: str, user_id: int | None = None,
        exclude_chat_id: str | None = None, limit: int = 5, offset: int = 0,
    ) -> list[dict]:
        """Klient szuka tylko we własnych rozmowach; cudzy user_id wymaga chats:read_all."""
        if user_id is not None and user_id != actor.user_id:
            actor.require("chats:read_all")
        elif user_id is None and not actor.can("chats:read_all"):
            actor.require("chats:read_own")
        match = fts_query(query)
        if match is None:
            return []
        sql = (
            "SELECT m.chat_id, c.title, m.user_id, m.role, m.created_at,"
            " snippet(messages_fts, 0, '[', ']', '…', 12) AS snippet"
            " FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid"
            " JOIN chats c ON c.chat_id = m.chat_id WHERE messages_fts MATCH ?"
        )
        params: list = [match]
        # Bez user_id: klient -> własne, pracownik -> wszystkie. Z user_id: tylko ten użytkownik.
        scope = user_id if user_id is not None else (None if actor.can("chats:read_all") else actor.user_id)
        if scope is not None:
            sql += " AND m.user_id = ?"
            params.append(scope)
        if exclude_chat_id:
            sql += " AND m.chat_id != ?"
            params.append(exclude_chat_id)
        sql += " ORDER BY bm25(messages_fts) LIMIT ? OFFSET ?"
        params += [max(1, min(limit, 20)), max(0, offset)]
        with self.db.connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    # --- fakty z rozmowy (D8) ---
    def load_facts(self, chat_id: str) -> dict:
        with self.db.connect() as conn:
            row = conn.execute("SELECT facts_json FROM chat_state WHERE chat_id = ?", (chat_id,)).fetchone()
        return json.loads(row["facts_json"]) if row else {}

    def set_fact(self, chat_id: str, key: str, value) -> dict:
        """Zmienia jeden fakt czatu poza turą (np. przełącznik Confuzilli) i zwraca komplet faktów."""
        facts = {**self.load_facts(chat_id), key: value}
        self.save_facts(chat_id, facts)
        return facts

    def save_facts(self, chat_id: str, facts: dict) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO chat_state (chat_id, facts_json, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(chat_id) DO UPDATE SET facts_json = excluded.facts_json, updated_at = excluded.updated_at",
                (chat_id, json.dumps(facts, ensure_ascii=False), now()),
            )
