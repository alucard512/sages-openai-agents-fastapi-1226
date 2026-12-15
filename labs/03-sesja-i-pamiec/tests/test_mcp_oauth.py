#!/usr/bin/env python3

import base64
import hashlib
import json
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app import create_app
from deps import get_agent_runner, get_reviewer, get_services
from shop_mcp.oauth import csrf_token

BASE = "http://localhost:9000"
REDIRECT = "http://localhost:53682/callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
INITIALIZE = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
}


@pytest.fixture
def client(svc):
    async def reviewer(claim, order):
        return {"recommendation": "accept", "reasoning": "test", "flags": []}

    app = create_app()
    app.dependency_overrides[get_services] = lambda: svc
    app.dependency_overrides[get_reviewer] = lambda: reviewer
    app.dependency_overrides[get_agent_runner] = lambda: None
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        yield c


def register(client, redirect=REDIRECT):
    return client.post("/register", json={
        "redirect_uris": [redirect], "client_name": "Claude Code", "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
    })


def start(client, client_id, state="xyz"):
    res = client.get("/authorize", params={
        "client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT, "code_challenge": CHALLENGE,
        "code_challenge_method": "S256", "state": state, "resource": f"{BASE}/mcp",
    })
    assert res.status_code == 302, res.text
    return parse_qs(urlparse(res.headers["location"]).query)["req"][0]


def consent(client, req, session, decision="allow", csrf=None):
    return client.post("/mcp-consent", data={
        "req": req, "csrf": csrf or csrf_token(session, req), "decision": decision,
    })


def exchange(client, client_id, code):
    return client.post("/token", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT, "client_id": client_id,
        "code_verifier": VERIFIER,
    })


def initialize(client, token):
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
               "Authorization": f"Bearer {token}"}
    return client.post("/mcp", headers=headers, content=json.dumps(INITIALIZE))


def test_metadane_serwera_autoryzacji(client):
    meta = client.get("/.well-known/oauth-authorization-server").json()
    assert meta["authorization_endpoint"].endswith("/authorize") and meta["registration_endpoint"].endswith("/register")
    assert "S256" in meta["code_challenge_methods_supported"]
    assert "none" in meta["token_endpoint_auth_methods_supported"]  # klient publiczny (Claude Code) + PKCE


def test_rejestracja_tylko_z_adresem_zwrotnym_na_localhost(client):
    assert register(client).status_code == 201
    assert register(client, "https://zly.example.com/callback").status_code == 400


def test_pelny_przeplyw_z_ekranem_zgody_z_cookie(client):
    client_id = register(client).json()["client_id"]
    req = start(client, client_id)

    # bez sesji: przekierowanie na logowanie z powrotem na ekran zgody
    res = client.get("/mcp-consent", params={"req": req})
    assert res.status_code == 303 and res.headers["location"].startswith("/login.html?next=%2Fmcp-consent")

    client.post("/login", json={"user_id": 1})
    session = client.cookies.get("auth_session")
    page = client.get("/mcp-consent", params={"req": req})
    assert page.status_code == 200 and "Anna Kowalska" in page.text and "Claude Code" in page.text
    assert "claims:create_own" in page.text and "claims:review" not in page.text  # uprawnienia roli klienta

    assert consent(client, req, session, csrf="zly").status_code == 403  # CSRF
    allow = consent(client, req, session)
    assert allow.status_code == 303
    callback = urlparse(allow.headers["location"])
    assert callback.netloc == "localhost:53682" and parse_qs(callback.query)["state"] == ["xyz"]
    code = parse_qs(callback.query)["code"][0]

    tokens = exchange(client, client_id, code)
    assert tokens.status_code == 200, tokens.text
    body = tokens.json()
    assert initialize(client, body["access_token"]).status_code == 200
    assert exchange(client, client_id, code).status_code == 400  # kod jednorazowy

    listed = client.get("/api/mcp/tokens").json()  # token OAuth należy do użytkownika z sesji (Anna)
    assert [(t["kind"], t["user_id"]) for t in listed] == [("oauth", 1)]

    refreshed = client.post("/token", data={
        "grant_type": "refresh_token", "refresh_token": body["refresh_token"], "client_id": client_id,
    })
    assert refreshed.status_code == 200 and initialize(client, refreshed.json()["access_token"]).status_code == 200
    reuse = client.post("/token", data={
        "grant_type": "refresh_token", "refresh_token": body["refresh_token"], "client_id": client_id,
    })
    assert reuse.status_code == 400  # rotacja: stary token odświeżania nie działa


def test_zgoda_wiaze_token_z_zalogowanym_uzytkownikiem_a_odmowa_konczy_przeplyw(client):
    client_id = register(client).json()["client_id"]
    client.post("/login", json={"user_id": 101})  # pracownik
    session = client.cookies.get("auth_session")
    req = start(client, client_id)
    code = parse_qs(urlparse(consent(client, req, session).headers["location"]).query)["code"][0]
    assert exchange(client, client_id, code).status_code == 200
    assert [(t["kind"], t["user_id"]) for t in client.get("/api/mcp/tokens").json()] == [("oauth", 101)]

    req2 = start(client, client_id, state="s2")
    deny = consent(client, req2, session, decision="deny")
    query = parse_qs(urlparse(deny.headers["location"]).query)
    assert query["error"] == ["access_denied"] and query["state"] == ["s2"]
    assert consent(client, req2, session).status_code == 400  # żądanie zużyte
