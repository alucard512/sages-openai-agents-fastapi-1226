#!/usr/bin/env python3

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from db import Database, now

PAT_TTL = timedelta(hours=24)  # token osobisty (Q11)
OAUTH_ACCESS_TTL = timedelta(hours=1)
OAUTH_REFRESH_TTL = timedelta(days=30)
TOKEN_PREFIX = "shp_"
SCOPE = "shop"  # jeden zakres (Q9) - uprawnienia wynikają z roli, nie z zakresu

PAT, OAUTH, REFRESH = "pat", "oauth", "refresh"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _later(ttl: timedelta) -> str:
    return (datetime.now(timezone.utc) + ttl).isoformat(timespec="microseconds")


class TokenService:
    """Tokeny dostępu do MCP w SQLite: w bazie tylko hash SHA-256, token jawny widać raz (przy tworzeniu)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def create(
        self, user_id: int, kind: str = PAT, name: str = "", client_id: str | None = None,
        ttl: timedelta | None = None, scopes: str = SCOPE,
    ) -> tuple[str, dict]:
        token = TOKEN_PREFIX + secrets.token_urlsafe(32)
        ttl = ttl or {PAT: PAT_TTL, OAUTH: OAUTH_ACCESS_TTL, REFRESH: OAUTH_REFRESH_TTL}[kind]
        with self.db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO mcp_tokens (token_hash, prefix, user_id, kind, client_id, scopes, name, created_at, expires_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (hash_token(token), token[:10], user_id, kind, client_id, scopes, name, now(), _later(ttl)),
            )
            row = conn.execute("SELECT * FROM mcp_tokens WHERE id = ?", (cur.lastrowid,)).fetchone()
        return token, self._public(row)

    def verify(self, token: str | None, kinds: tuple[str, ...] = (PAT, OAUTH)) -> dict | None:
        """Wiersz ważnego tokenu (nieunieważniony, niewygasły, właściwego rodzaju) albo None. Odnotowuje użycie."""
        if not token:
            return None
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM mcp_tokens WHERE token_hash = ?", (hash_token(token),)).fetchone()
            if row is None or row["kind"] not in kinds or row["revoked_at"] or row["expires_at"] <= now():
                return None
            conn.execute("UPDATE mcp_tokens SET last_used_at = ? WHERE id = ?", (now(), row["id"]))
        return dict(row)

    def list_for_user(self, user_id: int) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM mcp_tokens WHERE user_id = ? AND kind != ? ORDER BY id DESC", (user_id, REFRESH)
            ).fetchall()
        return [self._public(r) for r in rows]

    def revoke(self, user_id: int, token_id: int) -> bool:
        """Unieważnia token użytkownika (cudzy token = brak zmiany). Unieważnia też odświeżenia tego klienta."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT client_id FROM mcp_tokens WHERE id = ? AND user_id = ? AND revoked_at IS NULL", (token_id, user_id)
            ).fetchone()
            if row is None:
                return False
            conn.execute("UPDATE mcp_tokens SET revoked_at = ? WHERE id = ?", (now(), token_id))
            if row["client_id"]:
                conn.execute(
                    "UPDATE mcp_tokens SET revoked_at = ? WHERE user_id = ? AND client_id = ? AND kind = ?"
                    " AND revoked_at IS NULL", (now(), user_id, row["client_id"], REFRESH),
                )
        return True

    def revoke_plain(self, token: str) -> None:
        """Unieważnia token po wartości jawnej (endpoint /revoke OAuth)."""
        with self.db.connect() as conn:
            conn.execute("UPDATE mcp_tokens SET revoked_at = ? WHERE token_hash = ?", (now(), hash_token(token)))

    @staticmethod
    def _public(row) -> dict:
        """Widok bez hasha tokenu; status policzony z dat."""
        item = {k: row[k] for k in (
            "id", "prefix", "user_id", "kind", "client_id", "name", "created_at", "expires_at", "revoked_at", "last_used_at",
        )}
        item["status"] = "unieważniony" if row["revoked_at"] else ("wygasł" if row["expires_at"] <= now() else "aktywny")
        return item
