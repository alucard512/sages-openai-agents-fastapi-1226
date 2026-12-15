#!/usr/bin/env python3

import secrets

from db import Database, now


class AuthService:
    """Sesje logowania w SQLite: token z ciasteczka -> user_id. Przetrwają restart i --reload serwera."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def create(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO auth_sessions (token, user_id, created_at) VALUES (?, ?, ?)", (token, user_id, now())
            )
        return token

    def get_user_id(self, token: str | None) -> int | None:
        if not token:
            return None
        with self.db.connect() as conn:
            row = conn.execute("SELECT user_id FROM auth_sessions WHERE token = ?", (token,)).fetchone()
        return row["user_id"] if row else None

    def delete(self, token: str | None) -> None:
        if token:
            with self.db.connect() as conn:
                conn.execute("DELETE FROM auth_sessions WHERE token = ?", (token,))
