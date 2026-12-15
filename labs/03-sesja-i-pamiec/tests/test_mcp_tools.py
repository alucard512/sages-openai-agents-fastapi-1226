#!/usr/bin/env python3

import json

import pytest
from mcp_types import ElicitResult

from rbac import Actor
from shop_mcp.audit import AuditService
from tests.mcp_helpers import as_user

ANNA, JAN, EMP1, EMP2 = 1, 2, 101, 102


def names(client_result) -> set[str]:
    return {t.name for t in client_result.tools}


def call(server, user_id, tool, args=None, **client_kwargs):
    async def go(client):
        return await client.call_tool(tool, args or {})

    return as_user(server, user_id, go, **client_kwargs)


def text(result) -> str:
    return result.content[0].text


def elicit(**answer):
    async def callback(context, params):
        return ElicitResult(action="accept", content=answer)

    return callback


def test_lista_narzedzi_zalezy_od_roli(server):
    customer = as_user(server, ANNA, lambda c: c.list_tools())
    staff = as_user(server, EMP1, lambda c: c.list_tools())
    assert {"get_user_orders", "create_claim", "search_my_chats", "ask_assistant"} <= names(customer)
    assert not names(customer) & {"decide_claim", "take_claim", "list_claims_queue", "search_chats"}
    assert {"list_claims_queue", "take_claim", "decide_claim", "search_chats", "ask_assistant"} <= names(staff)
    assert not names(staff) & {"create_claim", "get_user_orders", "search_my_chats"}


def test_klient_widzi_tylko_swoje_i_audyt(server, svc):
    ok = call(server, ANNA, "get_order", {"order_id": 1001})
    assert not ok.is_error and json.loads(text(ok))["item"] == "Słuchawki bezprzewodowe"
    cudze = call(server, ANNA, "get_order", {"order_id": 1003})  # zamówienie Jana
    assert cudze.is_error and "Nie znaleziono" in text(cudze)
    audit = [(r["tool"], r["ok"]) for r in AuditService(svc.db).recent(ANNA)]
    assert audit == [("get_order", False), ("get_order", True)]


def test_wywolanie_narzedzia_bez_uprawnien_jest_odrzucone(server):
    result = call(server, ANNA, "decide_claim", {"claim_id": "R-1", "decision": "accept"})  # ukryte, ale wołane z ręki
    assert result.is_error and "Brak uprawnień" in text(result)
    result = call(server, EMP1, "create_claim", {"order_id": 1006, "kind": "zwrot", "reason": "x"})
    assert result.is_error


def test_create_claim_planuje_auto_review(server, svc, scheduled):
    result = call(server, ANNA, "create_claim", {"order_id": 1006, "kind": "zwrot", "reason": "nie pasuje"})
    assert not result.is_error
    claim = json.loads(text(result))
    assert claim["status"] == "received" and scheduled == [claim["claim_id"]]
    assert svc.claims.get_claim(claim["claim_id"], Actor(1, "customer"))["reason"] == "nie pasuje"


@pytest.mark.parametrize("mode", ["legacy", "auto"])  # starszy i nowy protokół elicitation
def test_create_claim_uzupelnia_brakujace_pola_formularzem(mode, server, scheduled):
    brak = call(server, ANNA, "create_claim", {"order_id": 1006})  # klient bez elicitation: czytelny błąd
    assert brak.is_error and "reason" in text(brak)
    result = call(
        server, ANNA, "create_claim", {"order_id": 1006},
        mode=mode, elicitation_callback=elicit(order_id=1006, kind="zwrot", reason="uszkodzony"),
    )
    assert not result.is_error and scheduled


@pytest.mark.parametrize("mode", ["legacy", "auto"])  # starszy i nowy protokół elicitation
def test_decyzja_pracownika_z_potwierdzeniem(mode, server, svc):
    assert not call(server, EMP1, "take_claim", {"claim_id": "R-1"}).is_error
    nie = call(
        server, EMP1, "decide_claim", {"claim_id": "R-1", "decision": "accept"},
        mode=mode, elicitation_callback=elicit(confirm=False),
    )
    assert nie.is_error and "anulowana" in text(nie)
    assert svc.claims.get_internal("R-1")["status"] == "under_review"  # nic się nie zmieniło
    tak = call(
        server, EMP1, "decide_claim", {"claim_id": "R-1", "decision": "accept"},
        mode=mode, elicitation_callback=elicit(confirm=True),
    )
    assert not tak.is_error and svc.claims.get_internal("R-1")["status"] == "accepted"


@pytest.mark.parametrize("mode", ["legacy", "auto"])  # starszy i nowy protokół elicitation
def test_odrzucenie_wymaga_powodu(mode, server, svc):
    call(server, EMP1, "take_claim", {"claim_id": "R-1"})
    brak = call(server, EMP1, "decide_claim", {"claim_id": "R-1", "decision": "reject"})
    assert brak.is_error and "uzasadnienia" in text(brak)
    ok = call(
        server, EMP1, "decide_claim", {"claim_id": "R-1", "decision": "reject"},
        mode=mode, elicitation_callback=elicit(reason="brak dowodu zakupu"),
    )
    assert not ok.is_error and svc.claims.get_internal("R-1")["status"] == "rejected"
    inny = call(server, EMP2, "decide_claim", {"claim_id": "R-1", "decision": "accept", "reason": "x"})
    assert inny.is_error  # drugi pracownik nie rozstrzyga cudzego/zamkniętego zgłoszenia


def test_ask_assistant_zapisuje_rozmowe_i_kontynuuje(server, svc, shop):
    first = json.loads(text(call(server, ANNA, "ask_assistant", {"message": "Gdzie moja paczka?"})))
    assert first["reply"] == "echo: Gdzie moja paczka?"
    chat = svc.chats.get(first["conversation_id"], ANNA)
    assert chat["title"].startswith("Gdzie moja")
    again = json.loads(text(call(server, ANNA, "ask_assistant", {"message": "dzięki", "conversation_id": chat["chat_id"]})))
    assert again["conversation_id"] == chat["chat_id"]
    cudza = call(server, JAN, "ask_assistant", {"message": "hej", "conversation_id": chat["chat_id"]})
    assert cudza.is_error  # cudzy czat = nieznaleziony
    policy = json.loads(text(call(server, ANNA, "check_policy_rules", {"question": "ile na zwrot?"})))
    assert "14 dni" in policy["answer"]


def test_resources_i_prompts_wg_roli(server):
    async def customer_listing(c):
        return await c.list_resources(), await c.list_resource_templates(), await c.list_prompts()

    async def staff_listing(c):
        return await c.list_resources(), await c.read_resource("shop://staff/queue")

    resources, templates, prompts = as_user(server, ANNA, customer_listing)
    uris = {str(r.uri) for r in resources.resources}
    assert {"shop://rules", "shop://me", "shop://me/orders"} <= uris and "shop://staff/queue" not in uris
    assert {t.uri_template for t in templates.resource_templates} == {"shop://claims/{claim_id}"}
    assert {p.name for p in prompts.prompts} == {"zglos_zwrot", "status_zgloszen"}

    staff_resources, queue = as_user(server, EMP1, staff_listing)
    assert "shop://staff/queue" in {str(r.uri) for r in staff_resources.resources}
    assert "R-1" in queue.contents[0].text

    try:
        as_user(server, ANNA, lambda c: c.read_resource("shop://claims/R-1"))  # cudze zgłoszenie
        raise AssertionError("klient nie powinien czytać cudzego zgłoszenia")
    except AssertionError:
        raise
    except Exception as exc:  # noqa: BLE001 - błąd protokołu z komunikatem "Nie znaleziono"
        assert "Nie znaleziono" in repr(exc)  # MCPError w ExceptionGroup
