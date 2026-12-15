#!/usr/bin/env python3

from datetime import timedelta

import pytest

from shop_mcp.audit import AuditService
from shop_mcp.tokens import OAUTH, PAT, REFRESH, TokenService, hash_token


@pytest.fixture
def tokens(db) -> TokenService:
    return TokenService(db)


def test_token_osobisty_hash_w_bazie_i_weryfikacja(tokens, db):
    token, info = tokens.create(1, PAT, name="laptop")
    assert token.startswith("shp_") and info["prefix"] == token[:10] and info["status"] == "aktywny"
    with db.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM mcp_tokens").fetchall()]
    assert rows[0]["token_hash"] == hash_token(token)
    assert token not in str(rows)  # jawny token nigdy nie trafia do bazy
    row = tokens.verify(token)
    assert row["user_id"] == 1
    assert tokens.verify("shp_nieznany") is None and tokens.verify(None) is None


def test_wygasniecie_i_uniewaznienie(tokens):
    token, info = tokens.create(1, PAT, ttl=timedelta(seconds=-1))
    assert tokens.verify(token) is None
    assert tokens.list_for_user(1)[0]["status"] == "wygasł"
    active, info = tokens.create(1, PAT)
    assert tokens.revoke(1, info["id"]) is True
    assert tokens.verify(active) is None
    assert tokens.list_for_user(1)[0]["status"] == "unieważniony"


def test_izolacja_uzytkownikow_i_rodzaje(tokens):
    token, info = tokens.create(1, PAT)
    assert tokens.revoke(2, info["id"]) is False  # cudzy token
    assert tokens.verify(token) is not None
    assert tokens.list_for_user(2) == []
    refresh, _ = tokens.create(1, REFRESH, client_id="c1")
    assert tokens.verify(refresh) is None  # odświeżenie nie jest tokenem dostępu
    assert tokens.verify(refresh, kinds=(REFRESH,)) is not None
    oauth, info = tokens.create(1, OAUTH, client_id="c1")
    assert tokens.revoke(1, info["id"]) is True  # unieważnienie dostępu OAuth unieważnia też odświeżenie klienta
    assert tokens.verify(refresh, kinds=(REFRESH,)) is None


def test_audyt_bez_argumentow(db):
    audit = AuditService(db)
    audit.record(1, "get_order", True)
    audit.record(1, "create_claim", False)
    audit.record(2, "get_order", True)
    assert [(r["tool"], r["ok"]) for r in audit.recent(1)] == [("create_claim", False), ("get_order", True)]
    assert set(audit.recent(1)[0]) == {"user_id", "tool", "ok", "created_at"}
