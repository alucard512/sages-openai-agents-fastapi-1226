#!/usr/bin/env python3

import json
import time
from datetime import datetime

import pytest
from chatkit.types import AssistantMessageContent, AssistantMessageItem, ThreadItemDoneEvent, WidgetItem
from fastapi.testclient import TestClient

from app import create_app
from chatkit_app import widgets
from chatkit_app.router import get_chatkit_server
from chatkit_app.server import ShopChatKitServer
from chatkit_app.store import SqliteStore
from deps import get_reviewer, get_services


async def fake_stream(app, agent_input):
    """Agent bez modelu: odpowiada echem i pokazuje widget formularza (jak narzędzie show_claim_form)."""
    ck = app.ck
    text = agent_input[-1]["content"][0]["text"] if agent_input else ""
    app.facts.issue = "test"
    yield ThreadItemDoneEvent(item=AssistantMessageItem(
        id=ck.generate_id("message"), thread_id=ck.thread.id, created_at=datetime.now(),
        content=[AssistantMessageContent(text=f"echo: {text}")],
    ))
    delivered = [o for o in app.svc.orders.get_user_orders(app.actor) if o["status"] == "dostarczone"]
    yield ThreadItemDoneEvent(item=WidgetItem(
        id=ck.generate_id("message"), thread_id=ck.thread.id, created_at=datetime.now(),
        widget=widgets.claim_form(delivered), copy_text="Formularz",
    ))


@pytest.fixture
def client(svc):
    async def reviewer(claim, order):
        return {"recommendation": "accept", "reasoning": "test", "flags": []}

    server = ShopChatKitServer(SqliteStore(svc.db), reviewer, fake_stream)
    app = create_app()
    app.dependency_overrides[get_services] = lambda: svc
    app.dependency_overrides[get_reviewer] = lambda: reviewer
    app.dependency_overrides[get_chatkit_server] = lambda: server
    with TestClient(app) as c:
        yield c


def login(c: TestClient, user_id: int) -> TestClient:
    assert c.post("/login", json={"user_id": user_id}).status_code == 200
    return c


def call(c: TestClient, type_: str, params: dict) -> list[dict] | dict:
    """Wywołanie protokołu ChatKit; strumień SSE zamieniamy na listę zdarzeń."""
    r = c.post("/ck/chatkit", content=json.dumps({"type": type_, "params": params}))
    assert r.status_code == 200, r.text
    if r.headers["content-type"].startswith("text/event-stream"):
        return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    return r.json()


def new_thread(c: TestClient, text: str = "Gdzie jest moja paczka?") -> tuple[str, list[dict]]:
    events = call(c, "threads.create", {"input": {
        "content": [{"type": "input_text", "text": text}], "attachments": [], "inference_options": {},
    }})
    return next(e["thread"]["id"] for e in events if e["type"] == "thread.created"), events


def action(c: TestClient, thread_id: str, type_: str, payload: dict, item_id: str | None = None) -> list[dict]:
    return call(c, "threads.custom_action", {
        "thread_id": thread_id, "item_id": item_id, "action": {"type": type_, "payload": payload},
    })


def wait_for_status(svc, claim_id: str, status: str) -> None:
    for _ in range(40):
        if svc.claims.get_internal(claim_id)["status"] == status:
            return
        time.sleep(0.05)
    pytest.fail(f"{claim_id} nie osiągnęło {status}")


def test_wymaga_logowania(client):
    assert client.post("/ck/chatkit", content=json.dumps({"type": "threads.list", "params": {"limit": 5}})).status_code == 401


def test_watek_historia_i_izolacja(client):
    login(client, 1)
    thread_id, events = new_thread(client)
    assert any(e["type"] == "thread.item.done" and e["item"]["type"] == "assistant_message" for e in events)
    listed = call(client, "threads.list", {"limit": 10, "order": "desc"})
    assert [t["id"] for t in listed["data"]] == [thread_id] and listed["data"][0]["title"].startswith("Gdzie jest")
    full = call(client, "threads.get_by_id", {"thread_id": thread_id})
    assert [i["type"] for i in full["items"]["data"]] == ["user_message", "assistant_message", "widget"]  # F5
    login(client, 2)  # inny klient w tym samym kliencie HTTP: nowe ciasteczko
    assert call(client, "threads.list", {"limit": 10, "order": "desc"})["data"] == []
    assert client.post("/ck/chatkit", content=json.dumps(
        {"type": "threads.get_by_id", "params": {"thread_id": thread_id}})).status_code == 404


def test_formularz_zgloszenia_i_powiadomienie(client, svc):
    login(client, 1)
    thread_id, _ = new_thread(client)
    events = action(client, thread_id, "claim.create", {"order_id": "1006", "kind": "zwrot", "reason": "nie pasuje"})
    assert any(e["type"] == "thread.item.done" and e["item"]["type"] == "widget" for e in events)
    claim = svc.claims.list_claims(svc.users.actor(svc.users.get_user(1)))[0]
    assert claim["claim_id"] == "R-2" and claim["source_chat_id"] == thread_id
    wait_for_status(svc, "R-2", "accepted")  # zwrot 159 zł w oknie 14 dni -> auto-accept (reguły)
    # fetchUpdates = threads.get_by_id: powiadomienie ląduje w wątku jako widget i przeżywa kolejne odświeżenie
    full = call(client, "threads.get_by_id", {"thread_id": thread_id})
    texts = json.dumps(full["items"]["data"], ensure_ascii=False)
    assert "zaakceptowane" in texts and "zwrócono 159.00 PLN" in texts
    again = call(client, "threads.get_by_id", {"thread_id": thread_id})
    assert json.dumps(again["items"]["data"], ensure_ascii=False).count("zaakceptowane") == texts.count("zaakceptowane")


def test_formularz_bledy_nie_przechodza_jako_wyjatki(client):
    login(client, 1)
    thread_id, _ = new_thread(client)
    events = action(client, thread_id, "claim.create", {"order_id": "1001", "kind": "zwrot", "reason": "x"})  # niedostarczone
    assert "nie zostało dostarczone" in json.dumps(events, ensure_ascii=False)
    events = action(client, thread_id, "claim.take", {"claim_id": "R-1"})  # klient nie ma claims:review
    assert "Brak uprawnienia" in json.dumps(events, ensure_ascii=False)
    events = action(client, thread_id, "nieznana.akcja", {})
    assert "Nieznana akcja" in json.dumps(events, ensure_ascii=False)


def test_preferencje_z_formularza(client, svc):
    login(client, 1)
    thread_id, _ = new_thread(client)
    action(client, thread_id, "prefs.save", {"lang": "en", "tone": "formalny", "verbosity": "krótko", "notify_channel": "sms"})
    assert svc.prefs.get(1) == {"lang": "en", "tone": "formalny", "verbosity": "krótko", "notify_channel": "sms"}
    events = action(client, thread_id, "prefs.save", {"lang": "xx"})
    assert "Niedozwolona wartość" in json.dumps(events, ensure_ascii=False)


def test_pracownik_przejmuje_i_decyduje(client, svc):
    login(client, 101)
    thread_id, _ = new_thread(client, "Pokaż kolejkę")
    events = action(client, thread_id, "claim.take", {"claim_id": "R-1"})
    assert "rozpatrywane przez pracownika" in json.dumps(events, ensure_ascii=False)
    events = action(client, thread_id, "claim.decide", {"claim_id": "R-1", "decision": "reject", "reason": ""})
    assert "wymaga uzasadnienia" in json.dumps(events, ensure_ascii=False)
    action(client, thread_id, "claim.decide", {"claim_id": "R-1", "decision": "reject", "reason": "brak gwarancji"})
    assert svc.claims.get_internal("R-1")["status"] == "rejected"
    login(client, 102)  # drugi pracownik nie ruszy cudzego zgłoszenia, a klient dostanie powiadomienie
    assert svc.claims.pending_notifications(2)[0]["claim_id"] == "R-1"
