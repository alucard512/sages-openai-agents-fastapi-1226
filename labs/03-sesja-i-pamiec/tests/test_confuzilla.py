#!/usr/bin/env python3

import asyncio
import json
from datetime import datetime

import pytest
from chatkit.types import AssistantMessageContent, AssistantMessageItem, ThreadItemDoneEvent
from fastapi.testclient import TestClient

from app import create_app
from chatkit_app.router import get_chatkit_server
from chatkit_app.server import ShopChatKitServer
from chatkit_app.store import SqliteStore
from deps import get_agent_runner, get_confuzilla, get_reviewer, get_services
from shop_agents.confuzilla import ConfuzillaUnavailable
from shop_agents.context import AppContext, ConversationFacts
from shop_agents.runner import staff_agent


class FakeHub:
    """Połączenie z Confuzillą bez procesu Node: albo zwraca atrapę serwera MCP, albo zgłasza awarię."""

    def __init__(self, fail: str | None = None) -> None:
        self.fail, self.server, self.started = fail, object(), 0

    async def ensure_started(self):
        if self.fail:
            raise ConfuzillaUnavailable(self.fail)
        self.started += 1
        return self.server

    def status(self) -> dict:
        return {"running": not self.fail, "tools": ["search_issues"], "error": self.fail}

    async def stop(self) -> None:
        pass


@pytest.fixture
def hub() -> FakeHub:
    return FakeHub()


@pytest.fixture
def client(svc, hub):
    async def reviewer(claim, order):
        return {"recommendation": "accept", "reasoning": "test", "flags": []}

    app = create_app()
    app.dependency_overrides[get_services] = lambda: svc
    app.dependency_overrides[get_agent_runner] = lambda: None
    app.dependency_overrides[get_reviewer] = lambda: reviewer
    app.dependency_overrides[get_confuzilla] = lambda: hub
    with TestClient(app) as c:
        yield c


def login(client: TestClient, user_id: int) -> None:
    assert client.post("/login", json={"user_id": user_id}).status_code == 200


def ctx_for(svc, user_id: int, enabled: bool) -> AppContext:
    return AppContext(
        user=svc.users.get_user(user_id), actor=svc.users.actor(svc.users.get_user(user_id)), chat_id="c1", svc=svc,
        facts=ConversationFacts(confuzilla=enabled),
    )


def test_przelacznik_per_czat_zapisuje_fakt_i_startuje_polaczenie(client, hub):
    login(client, 101)
    chat_id = client.post("/api/chats").json()["chat_id"]
    other = client.post("/api/chats").json()["chat_id"]
    res = client.put(f"/api/chats/{chat_id}/confuzilla", json={"enabled": True})
    assert res.status_code == 200 and res.json()["enabled"] is True and hub.started == 1
    assert client.get(f"/api/chats/{chat_id}").json()["facts"]["confuzilla"] is True  # F5 odtwarza przełącznik
    assert "confuzilla" not in client.get(f"/api/chats/{other}").json()["facts"]  # inny czat bez zmian
    client.put(f"/api/chats/{chat_id}/confuzilla", json={"enabled": False})
    assert client.get(f"/api/chats/{chat_id}").json()["facts"]["confuzilla"] is False
    assert client.get("/api/confuzilla").json()["tools"] == ["search_issues"]


def test_klient_nie_ma_dostepu_do_confuzilli(client):
    login(client, 1)
    chat_id = client.post("/api/chats").json()["chat_id"]
    assert client.put(f"/api/chats/{chat_id}/confuzilla", json={"enabled": True}).status_code == 403
    assert client.get("/api/confuzilla").status_code == 403


def test_awaria_polaczenia_to_503_i_przelacznik_zostaje_wylaczony(client, hub):
    hub.fail = "brak Node"
    login(client, 101)
    chat_id = client.post("/api/chats").json()["chat_id"]
    res = client.put(f"/api/chats/{chat_id}/confuzilla", json={"enabled": True})
    assert res.status_code == 503 and "brak Node" in res.json()["detail"]
    assert "confuzilla" not in client.get(f"/api/chats/{chat_id}").json()["facts"]


def test_agent_staff_dostaje_serwer_mcp_tylko_gdy_przelacznik_wlaczony(svc, hub):
    on = asyncio.run(staff_agent(ctx_for(svc, 101, True), hub))
    assert on.mcp_servers == [hub.server]
    off = asyncio.run(staff_agent(ctx_for(svc, 101, False), hub))
    assert off.mcp_servers == [] and hub.started == 1  # wyłączony przełącznik nie uruchamia połączenia


def test_agent_staff_awaria_polaczenia_bez_narzedzi_ale_z_informacja(svc):
    agent = asyncio.run(staff_agent(ctx_for(svc, 101, True), FakeHub(fail="brak Node")))
    assert agent.mcp_servers == []
    ctx = type("W", (), {"context": ctx_for(svc, 101, True)})()
    assert "brak Node" in agent.instructions(ctx, agent)


def test_klient_nigdy_nie_dostaje_confuzilli(svc, hub):
    agent = asyncio.run(staff_agent(ctx_for(svc, 1, True), hub))  # flaga w faktach nie wystarcza bez uprawnienia
    assert agent.mcp_servers == [] and hub.started == 0


# --- ChatKit: Confuzilla jako narzędzie w composerze ---
def test_chatkit_narzedzie_composera_wlacza_confuzille_na_czas_wyboru(svc):
    seen: list[bool] = []

    async def stream(app, agent_input):
        seen.append(app.facts.confuzilla)
        yield ThreadItemDoneEvent(item=AssistantMessageItem(
            id=app.ck.generate_id("message"), thread_id=app.ck.thread.id, created_at=datetime.now(),
            content=[AssistantMessageContent(text="ok")],
        ))

    async def reviewer(claim, order):
        return {"recommendation": "accept", "reasoning": "test", "flags": []}

    server = ShopChatKitServer(SqliteStore(svc.db), reviewer, stream)
    app = create_app()
    app.dependency_overrides[get_services] = lambda: svc
    app.dependency_overrides[get_reviewer] = lambda: reviewer
    app.dependency_overrides[get_chatkit_server] = lambda: server

    def send(c, type_, params):
        r = c.post("/ck/chatkit", content=json.dumps({"type": type_, "params": params}))
        assert r.status_code == 200, r.text
        return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]

    def message(text, choice=None):
        options = {"tool_choice": {"id": choice}} if choice else {}
        return {"content": [{"type": "input_text", "text": text}], "attachments": [], "inference_options": options}

    with TestClient(app) as c:
        login(c, 101)
        events = send(c, "threads.create", {"input": message("Pokaż zadania", "confuzilla")})
        thread_id = next(e["thread"]["id"] for e in events if e["type"] == "thread.created")
        send(c, "threads.add_user_message", {"thread_id": thread_id, "input": message("A teraz bez")})
        login(c, 1)  # klient: nawet z wyborem narzędzia flaga się nie włącza
        send(c, "threads.create", {"input": message("Hej", "confuzilla")})
    assert seen == [True, False, False]
