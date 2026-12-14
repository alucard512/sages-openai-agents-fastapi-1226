#!/usr/bin/env python3

import asyncio

import app as app_module
from deps import get_current_user


def test_protected_endpoints_require_login(client):
    for path in ("/api/me", "/api/orders", "/api/orders/1", "/api/tracking/PL000000001"):
        assert client.get(path).status_code == 401
    assert client.post("/chat", json={"message": "hej"}).status_code == 401


def test_list_users_is_public(client):
    assert [u["user_id"] for u in client.get("/api/users").json()] == [1, 2]


def test_login_unknown_user(client):
    assert client.post("/login", json={"user_id": 99}).status_code == 401


def test_login_me_logout(client):
    assert client.post("/login", json={"user_id": 1}).json()["name"] == "Test Jeden"
    assert client.get("/api/me").json()["user_id"] == 1
    assert client.post("/logout").status_code == 204
    assert client.get("/api/me").status_code == 401


def test_forged_cookie_rejected(client):
    client.cookies.set("auth_session", "sfalszowany")
    assert client.get("/api/me").status_code == 401


def test_orders_only_own(logged_in):
    assert [o["order_id"] for o in logged_in.get("/api/orders").json()] == [1]
    assert logged_in.get("/api/orders/1").json()["status"] == "wysłane"
    assert logged_in.get("/api/orders/2").status_code == 404


def test_tracking_only_own(logged_in):
    assert logged_in.get("/api/tracking/PL000000001").json()["carrier"] == "InPost"
    assert logged_in.get("/api/tracking/PL000000002").status_code == 404


def test_override_current_user_skips_login(client):
    # Podmiana get_current_user - test trasy bez logowania.
    client.app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 2, "name": "Test Dwa", "email": "dwa@example.com",
    }
    assert [o["order_id"] for o in client.get("/api/orders").json()] == [2]


def test_chat_new_session_and_history_continues(logged_in, agent):
    first = logged_in.post("/chat", json={"message": "cześć"}).json()
    assert first["reply"] == "odpowiedź testowa"
    session_id = first["session_id"]

    logged_in.post("/chat", json={"message": "a teraz?", "session_id": session_id})
    _, history = agent.calls[-1]
    assert [m["content"] for m in history] == ["cześć", "odpowiedź testowa", "a teraz?"]


def test_chat_history_not_shared_between_users(client, agent):
    client.post("/login", json={"user_id": 1})
    session_id = client.post("/chat", json={"message": "tajne"}).json()["session_id"]
    client.post("/logout")

    client.post("/login", json={"user_id": 2})
    client.post("/chat", json={"message": "hej", "session_id": session_id})
    _, history = agent.calls[-1]
    assert [m["content"] for m in history] == ["hej"]


def test_chat_timeout_returns_504_and_skips_history(logged_in, agent, histories, monkeypatch):
    async def never(user, history):
        await asyncio.sleep(10)

    agent.run = never
    monkeypatch.setattr(app_module, "CHAT_TIMEOUT_SECONDS", 0.01)
    response = logged_in.post("/chat", json={"message": "hej", "session_id": "s1"})
    assert response.status_code == 504
    assert histories.get(1, "s1") == []


def test_chat_agent_error_returns_generic_500(users, orders, auth_sessions, histories, agent):
    from fastapi.testclient import TestClient

    from app import create_app
    from deps import (
        get_agent_runner, get_auth_sessions, get_histories, get_order_service, get_user_repo,
    )

    app = create_app()
    app.dependency_overrides.update({
        get_user_repo: lambda: users,
        get_order_service: lambda: orders,
        get_auth_sessions: lambda: auth_sessions,
        get_histories: lambda: histories,
        get_agent_runner: lambda: agent,
    })
    agent.error = RuntimeError("sekret")
    client = TestClient(app, raise_server_exceptions=False)
    client.post("/login", json={"user_id": 1})
    response = client.post("/chat", json={"message": "hej"})
    assert response.status_code == 500
    assert "sekret" not in response.text


def test_chat_validates_empty_message(logged_in):
    assert logged_in.post("/chat", json={"message": ""}).status_code == 422
