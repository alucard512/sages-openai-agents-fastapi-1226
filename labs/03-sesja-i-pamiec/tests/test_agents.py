#!/usr/bin/env python3

import asyncio
import json

from agents import RunContextWrapper
from agents.tool_context import ToolContext

from shop_agents.agents import make_staff, make_triage
from shop_agents.history import to_ui_items
from shop_agents.instructions import instructions
from shop_agents.review import resume_unfinished, run_auto_review
from shop_agents.runner import keep_complete_turns
from shop_agents.tools import create_claim, search_my_chats, update_preferences
from shop_agents.tools_staff import decide_claim, take_claim
from shop_agents.turn import finish_turn
from tests.conftest import EMP1, JAN


def call(tool, ctx, **args):
    """Wywołuje narzędzie tak jak SDK: przez on_invoke_tool z JSON-em argumentów."""
    payload = json.dumps(args)
    tool_ctx = ToolContext(ctx, tool_name=tool.name, tool_call_id="test", tool_arguments=payload)
    out = asyncio.run(tool.on_invoke_tool(tool_ctx, payload))
    return json.loads(out) if isinstance(out, str) and out[:1] in "{[" else out


def test_instrukcje_zawieraja_prefs_fakty_i_powiadomienia(svc, make_ctx):
    ctx = make_ctx(1)
    build = instructions("BAZA")
    assert "po polsku" in build(RunContextWrapper(ctx), None)

    call(update_preferences, ctx, lang="en", tone=None, verbosity=None, notify_channel="sms")
    ctx.facts.active_order_id = 1006
    ctx.notifications = [{"id": 1, "text": "Zgłoszenie R-9 zostało zaakceptowane"}]
    text = build(RunContextWrapper(ctx), None)  # ten sam kontekst -> zmiana widoczna od razu (D6)
    assert "po angielsku" in text and "aktywne zamówienie: 1006" in text and "R-9" in text and "sms" in text
    assert text.startswith("WAŻNE")  # powiadomienie na początku instrukcji
    assert "R-9" not in instructions("BAZA", notify=False)(RunContextWrapper(ctx), None)
    assert svc.prefs.get(1)["lang"] == "en"  # zapisane trwale


def test_update_preferences_odrzuca_zla_wartosc(make_ctx):
    ctx = make_ctx(1)
    out = call(update_preferences, ctx, lang="de", tone=None, verbosity=None, notify_channel=None)
    assert "error" in out and ctx.user["lang"] == "pl"


def test_create_claim_ustawia_fakty_i_kolejke_review(make_ctx):
    ctx = make_ctx(1)
    out = call(create_claim, ctx, order_id=1006, kind="zwrot", reason="nie pasuje")
    assert out["status"] == "received"
    assert ctx.new_claims == [out["claim_id"]] and ctx.facts.active_claim_id == out["claim_id"]
    assert "error" in call(create_claim, ctx, order_id=1003, kind="zwrot", reason="x")  # cudze zamówienie


def test_rbac_narzedzia_pracownika_ukryte_przed_klientem(make_ctx):
    anna, emp = make_ctx(1), make_ctx(101)
    assert not take_claim.is_enabled(RunContextWrapper(anna), None)
    assert take_claim.is_enabled(RunContextWrapper(emp), None)
    assert not create_claim.is_enabled(RunContextWrapper(emp), None)
    # poziom 2: nawet po ominięciu is_enabled serwis odmawia
    assert "error" in call(take_claim, anna, claim_id="R-1")


def test_staff_przejmuje_i_decyduje_narzedziami(make_ctx):
    e1, e2 = make_ctx(101), make_ctx(102)
    assert call(take_claim, e1, claim_id="R-1")["status"] == "under_review"
    assert "inny pracownik" in call(decide_claim, e2, claim_id="R-1", decision="accept", reason="ok")["error"]
    assert call(decide_claim, e1, claim_id="R-1", decision="accept", reason="ok")["status"] == "accepted"


def test_wyszukiwanie_rozmow_wylacza_biezacy_czat(svc, make_ctx):
    old = make_ctx(1)
    finish_turn(old, "Pytałem o klawiaturę mechaniczną", "Jest w drodze.")
    new = make_ctx(1)
    found = call(search_my_chats, new, query="klawiatura", limit=5, offset=0)
    assert found and found[0]["chat_id"] == old.chat_id
    assert call(search_my_chats, old, query="klawiatura", limit=5, offset=0) == []  # bieżący czat pominięty


def test_finish_turn_zapisuje_fakty_i_doreczenie(svc, make_ctx):
    ctx = make_ctx(2)
    claim = svc.claims.create_claim(JAN, 1003, "zwrot", "wada")
    svc.claims.start_auto_review(claim["claim_id"])
    svc.claims.to_human_gate(claim["claim_id"], {"recommendation": "accept", "reasoning": "", "flags": []})
    svc.claims.take(claim["claim_id"], EMP1)
    svc.claims.decide(claim["claim_id"], EMP1, "reject", "uszkodzenie z winy klienta")
    ctx = make_ctx(2)  # nowa tura -> niedoręczone powiadomienie
    assert len(ctx.notifications) == 1
    ctx.facts.notes = ["klient woli kuriera"]
    finish_turn(ctx, "a kiedy dostawa?", "Dostawa trwa 2-3 dni.")  # model pominął powiadomienie - UI i tak je pokazało
    assert make_ctx(2, ctx.chat_id).notifications == []
    assert svc.chats.load_facts(ctx.chat_id)["notes"] == ["klient woli kuriera"]


def test_auto_review_latwy_przypadek_bez_llm(svc):
    claim = svc.claims.create_claim(make_anna(), 1006, "zwrot", "nie pasuje")

    async def nie_wolac(c, o):
        raise AssertionError("reguły wystarczą, LLM nie powinien być wołany")

    done = asyncio.run(run_auto_review(svc.claims, svc.orders, claim["claim_id"], nie_wolac))
    assert done["status"] == "accepted" and done["refunded"] == 159.0


def test_auto_review_trudny_przypadek_trafia_do_czlowieka_i_odzyskuje_po_bledzie(svc):
    claim = svc.claims.create_claim(JAN, 1003, "zwrot", "wada")  # 899 zł
    cid = claim["claim_id"]

    async def psuje(c, o):
        raise RuntimeError("limit API")

    assert asyncio.run(run_auto_review(svc.claims, svc.orders, cid, psuje)) is None
    assert svc.claims.get_internal(cid)["status"] == "auto_review"  # nie zginęło

    async def rekomenduje(c, o):
        return {"recommendation": "accept", "reasoning": "ok", "flags": []}

    asyncio.run(resume_unfinished(svc.claims, svc.orders, rekomenduje))  # "restart serwera"
    gated = svc.claims.get_internal(cid)
    assert gated["status"] == "awaiting_human_review"
    assert any("kwota" in f for f in gated["recommendation"]["flags"])


def make_anna():
    from tests.conftest import ANNA
    return ANNA


def test_historia_dla_frontu_filtruje_i_zwija_typy():
    items = [
        {"role": "user", "content": "Cześć"},
        {"type": "reasoning", "summary": []},
        {"type": "function_call", "name": "get_order", "arguments": "{}", "call_id": "c1"},
        {"type": "function_call_output", "call_id": "c1", "output": "{...}"},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Hej!"}]},
    ]
    assert [i["kind"] for i in to_ui_items(items)] == ["message", "tool_call", "tool_output", "message"]


def test_keep_complete_turns_przycina_do_wiadomosci_uzytkownika():
    history = [{"type": "function_call_output", "call_id": "x"}, {"role": "user", "content": "a"}, {"role": "assistant"}]
    assert keep_complete_turns(history, [{"role": "user", "content": "b"}])[0]["content"] == "a"
    assert keep_complete_turns([{"type": "function_call_output"}], [{"role": "user"}]) == [{"role": "user"}]


def test_agenci_sie_buduja():
    triage = make_triage()
    assert {h.agent_name for h in triage.handoffs} == {"orders", "claims"}
    assert "check_policy_rules" in [t.name for t in triage.tools]
    assert "decide_claim" in [t.name for t in make_staff().tools]
