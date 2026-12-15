#!/usr/bin/env python3

import json

import pytest
from fastapi.testclient import TestClient

from app import create_app
from deps import get_agent_runner, get_reviewer, get_services
from shop_agents.turn import session_for


class FakeAgent:
    """Fałszywy agent bez modelu: zapisuje elementy do prawdziwej SQLiteSession (jak SDK) i opcjonalnie składa zgłoszenie."""

    def __init__(self) -> None:
        self.claim_for: dict | None = None  # {"order_id":..., "kind":...} -> tura tworzy zgłoszenie

    async def _turn(self, ctx, message: str) -> str:
        reply = f"echo: {message}"
        if self.claim_for:
            claim = ctx.svc.claims.create_claim(ctx.actor, self.claim_for["order_id"], self.claim_for["kind"], "test", ctx.chat_id)
            ctx.new_claims.append(claim["claim_id"])
            ctx.facts.active_claim_id = claim["claim_id"]
        await session_for(ctx.svc, ctx.user["user_id"], ctx.chat_id).add_items([
            {"role": "user", "content": message},
            {"type": "function_call", "name": "get_order", "arguments": "{}", "call_id": "c1"},
            {"type": "function_call_output", "call_id": "c1", "output": "{}"},
            {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": reply}]},
        ])
        return reply

    async def run(self, ctx, message):
        return await self._turn(ctx, message)

    async def stream(self, ctx, message):
        yield {"type": "tool_called", "name": "get_order", "arguments": "{}"}
        yield {"type": "delta", "text": "echo"}
        yield {"type": "final", "text": await self._turn(ctx, message)}


@pytest.fixture
def agent() -> FakeAgent:
    return FakeAgent()


@pytest.fixture
def client(svc, agent):
    async def reviewer(claim, order):
        return {"recommendation": "accept", "reasoning": "test", "flags": []}

    app = create_app()
    app.dependency_overrides[get_services] = lambda: svc
    app.dependency_overrides[get_agent_runner] = lambda: agent
    app.dependency_overrides[get_reviewer] = lambda: reviewer
    with TestClient(app) as c:
        yield c


def login(client: TestClient, user_id: int) -> TestClient:
    assert client.post("/login", json={"user_id": user_id}).status_code == 200
    return client


def test_wymaga_logowania(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/chats").status_code == 401
    assert client.post("/login", json={"user_id": 999}).status_code == 401


def test_me_i_preferencje(client):
    login(client, 1)
    me = client.get("/api/me").json()
    assert me["role"] == "customer" and "claims:review" not in me["permissions"]
    assert client.patch("/api/me/preferences", json={"lang": "en"}).json()["lang"] == "en"
    assert client.patch("/api/me/preferences", json={"lang": "de"}).status_code == 422


def test_f5_odtwarza_czat_z_sesji(client):
    login(client, 1)
    chat = client.post("/api/chats").json()
    reply = client.post(f"/api/chats/{chat['chat_id']}/messages", json={"message": "Gdzie paczka?"}).json()
    assert reply["reply"] == "echo: Gdzie paczka?"
    # "F5": nowe żądanie o ten sam czat -> historia z SQLite, w tym narzędzia (D17)
    detail = client.get(f"/api/chats/{chat['chat_id']}").json()
    assert [i["kind"] for i in detail["items"]] == ["message", "tool_call", "tool_output", "message"]
    assert detail["title"] == "Gdzie paczka?"
    assert client.get("/api/chats").json()[0]["chat_id"] == chat["chat_id"]


def test_izolacja_czatow_miedzy_uzytkownikami(client):
    login(client, 1)
    chat_id = client.post("/api/chats").json()["chat_id"]
    login(client, 2)
    assert client.get(f"/api/chats/{chat_id}").status_code == 404
    assert client.post(f"/api/chats/{chat_id}/messages", json={"message": "hej"}).status_code == 404
    assert client.get("/api/chats").json() == []


def test_logowanie_przezywa_restart_serwera(svc, agent):
    def new_client():
        app = create_app()
        app.dependency_overrides[get_services] = lambda: svc
        app.dependency_overrides[get_agent_runner] = lambda: agent
        return TestClient(app)

    first = new_client()
    first.post("/login", json={"user_id": 1})
    second = new_client()  # "restart": nowa aplikacja, ta sama baza, to samo ciasteczko
    second.cookies.update(first.cookies)
    assert second.get("/api/me").json()["user_id"] == 1


def test_stream_sse_i_zapis_tury(client):
    login(client, 1)
    chat_id = client.post("/api/chats").json()["chat_id"]
    with client.stream("POST", f"/api/chats/{chat_id}/stream", json={"message": "hej"}) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    assert [e["type"] for e in events] == ["tool_called", "delta", "done"]
    assert events[-1]["reply"] == "echo: hej"
    assert client.get(f"/api/chats/{chat_id}").json()["title"] == "hej"


def test_zgloszenie_z_czatu_przechodzi_auto_review_w_tle(client, agent):
    login(client, 2)
    agent.claim_for = {"order_id": 1003, "kind": "zwrot"}  # 899 zł -> bramka człowieka
    chat_id = client.post("/api/chats").json()["chat_id"]
    client.post(f"/api/chats/{chat_id}/messages", json={"message": "zwrot monitora"})
    claims = client.get("/api/claims").json()
    new = next(c for c in claims if c["order_id"] == 1003)
    assert new["status"] == "awaiting_human_review"  # BackgroundTasks wykonały się po odpowiedzi
    assert client.get(f"/api/claims/{new['claim_id']}").json()["events"][-1]["to_status"] == "awaiting_human_review"


def test_rbac_reklamacji_w_api(client):
    login(client, 1)
    assert client.post("/api/claims/R-1/take").status_code == 403  # klient nie przejmuje
    assert client.get("/api/claims/R-1").status_code == 404  # cudze = nie znaleziono
    login(client, 101)
    assert client.get("/api/claims", params={"status": "awaiting_human_review"}).json()[0]["claim_id"] == "R-1"
    assert client.post("/api/claims/R-1/take").json()["status"] == "under_review"
    login(client, 102)
    r = client.post("/api/claims/R-1/decision", json={"decision": "accept"})
    assert r.status_code == 409  # przejęte przez e1
    login(client, 101)
    assert client.post("/api/claims/R-1/decision", json={"decision": "reject"}).status_code == 422  # brak powodu
    done = client.post("/api/claims/R-1/decision", json={"decision": "accept", "reason": "ok"}).json()
    assert done["status"] == "accepted"


def test_wyszukiwanie_rozmow_w_api(client):
    login(client, 2)
    chat_id = client.post("/api/chats").json()["chat_id"]
    client.post(f"/api/chats/{chat_id}/messages", json={"message": "reklamacja myszki"})
    assert client.get("/api/search/chats", params={"q": "myszka"}).json()[0]["chat_id"] == chat_id
    assert client.get("/api/search/chats", params={"q": "myszka", "user_id": 1}).status_code == 403
    login(client, 101)
    assert client.get("/api/search/chats", params={"q": "myszka", "user_id": 2}).json()[0]["user_id"] == 2


def test_powiadomienie_o_zgloszeniu_dociera_deterministycznie(client, svc):
    """Zmiana statusu zgłoszenia -> następna tura klienta dostaje zdarzenie notification (niezależnie od modelu)."""
    login(client, 2)
    client.post("/login", json={"user_id": 101})  # pracownik e1 (to samo ciasteczko - kolejno)
    client.post("/api/claims/R-1/take")
    client.post("/api/claims/R-1/decision", json={"decision": "reject", "reason": "uszkodzenie mechaniczne"})
    login(client, 2)
    chat_id = client.post("/api/chats").json()["chat_id"]
    with client.stream("POST", f"/api/chats/{chat_id}/stream", json={"message": "hej"}) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    assert events[0]["type"] == "notification" and "R-1" in events[0]["text"] and "odrzucone" in events[0]["text"]
    again = client.post(f"/api/chats/{chat_id}/messages", json={"message": "jeszcze raz"}).json()
    assert again["notifications"] == []  # doręczone tylko raz
