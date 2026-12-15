#!/usr/bin/env python3

from db import Database, now


class AuditService:
    """Audyt wywołań narzędzi MCP: tylko nazwa narzędzia, user_id, czas i wynik (bez argumentów i tokenów)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def record(self, user_id: int, tool: str, ok: bool) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO mcp_audit (user_id, tool, ok, created_at) VALUES (?, ?, ?, ?)",
                (user_id, tool, 1 if ok else 0, now()),
            )

    def recent(self, user_id: int | None = None, limit: int = 50) -> list[dict]:
        sql, params = "SELECT user_id, tool, ok, created_at FROM mcp_audit", []
        if user_id is not None:
            sql += " WHERE user_id = ?"
            params.append(user_id)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, min(limit, 200)))
        with self.db.connect() as conn:
            return [dict(r) | {"ok": bool(r["ok"])} for r in conn.execute(sql, params).fetchall()]
