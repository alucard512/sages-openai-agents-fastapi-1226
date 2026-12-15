#!/usr/bin/env python3

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import create_app
from deps import get_agent_runner, get_reviewer, get_services
from shop_mcp.tokens import PAT, TokenService

BASE = "http://localhost:9000"  # host dozwolony przez ochronę przed DNS rebinding
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
INITIALIZE = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
}


@pytest.fixture
def client(svc):
    async def reviewer(claim, order):
        return {"recommendation": "accept", "reasoning": "test", "flags": []}

    app = create_app()
    app.dependency_overrides[get_services] = lambda: svc
    app.dependency_overrides[get_reviewer] = lambda: reviewer
    app.dependency_overrides[get_agent_runner] = lambda: None
    with TestClient(app, base_url=BASE) as c:
        yield c


def initialize(client: TestClient, token: str | None):
    headers = dict(MCP_HEADERS)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return client.post("/mcp", headers=headers, content=json.dumps(INITIALIZE))


def test_bez_tokenu_401_z_metadanymi_zasobu(client):
    res = initialize(client, None)
    assert res.status_code == 401
    assert "resource_metadata" in res.headers["www-authenticate"]
    meta = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert meta["resource"].endswith("/mcp") and meta["authorization_servers"]


def test_token_osobisty_otwiera_sesje_a_zly_wygasly_i_uniewazniony_nie(client, svc):
    tokens = TokenService(svc.db)
    good, info = tokens.create(1, PAT)
    assert initialize(client, good).status_code == 200
    assert initialize(client, "shp_zmyslony").status_code == 401
    expired, _ = tokens.create(1, PAT, ttl=timedelta(seconds=-1))
    assert initialize(client, expired).status_code == 401
    tokens.revoke(1, info["id"])
    assert initialize(client, good).status_code == 401


def test_api_tokenow_wymaga_logowania_i_izoluje_uzytkownikow(client, svc):
    assert client.get("/api/mcp/tokens").status_code == 401
    assert client.post("/login", json={"user_id": 1}).status_code == 200
    created = client.post("/api/mcp/tokens", json={"name": "laptop"})
    assert created.status_code == 201
    body = created.json()
    assert body["token"].startswith("shp_") and body["token"] in body["commands"]["http"]
    assert "--header" in body["commands"]["http"] and "SHOP_MCP_TOKEN=" in body["commands"]["stdio"]
    assert initialize(client, body["token"]).status_code == 200  # token działa na /mcp
    listed = client.get("/api/mcp/tokens").json()
    assert [t["name"] for t in listed] == ["laptop"] and "token" not in listed[0]
    assert client.delete(f"/api/mcp/tokens/{body['info']['id']}").status_code == 204
    assert initialize(client, body["token"]).status_code == 401
    # cudzy token: drugi użytkownik nie może go unieważnić
    other, info = TokenService(svc.db).create(2, PAT)
    assert client.delete(f"/api/mcp/tokens/{info['id']}").status_code == 404
    assert initialize(client, other).status_code == 200


def test_istniejace_trasy_dzialaja_obok_mcp(client):
    assert client.get("/login.html").status_code == 200  # StaticFiles nadal obsługuje resztę
    assert client.get("/api/users").status_code == 200


def test_ruch_klienta_mcp_dostaje_odpowiedz_bez_content_length(client):
    # D15-D17: pośrednik na loopbacku psuje odpowiedzi z Content-Length dla ścieżek /mcp i żądań z MCP-Protocol-Version
    url = "/.well-known/oauth-protected-resource/mcp"
    assert "content-length" not in client.get(url).headers  # ścieżka kończy się na /mcp
    assert "content-length" not in client.post("/mcp", content="{}").headers
    assert "content-length" not in client.get("/api/mcp/info", headers={"MCP-Protocol-Version": "2025-06-18"}).headers
    assert "content-length" in client.get("/api/mcp/info").headers  # zwykły ruch bez zmian
