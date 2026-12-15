#!/usr/bin/env python3

import pytest

from services.auth import AuthService
from services.chats import ChatNotFound, ChatService, fts_query
from rbac import PermissionDenied
from tests.conftest import ANNA, EMP1, JAN


@pytest.fixture
def chats(db) -> ChatService:
    return ChatService(db)


def test_czat_nalezy_do_wlasciciela(chats):
    chat = chats.create(1)
    assert chats.get(chat["chat_id"], 1)["user_id"] == 1
    with pytest.raises(ChatNotFound):
        chats.get(chat["chat_id"], 2)  # cudzy czat = nie znaleziono


def test_tytul_z_pierwszej_wiadomosci_i_kolejnosc(chats):
    a, b = chats.create(1), chats.create(1)
    chats.record_turn(a["chat_id"], 1, "Gdzie jest moja paczka 1002?", "Jest w drodze.")
    chats.record_turn(a["chat_id"], 1, "Dziękuję", "Proszę.")
    assert chats.get(a["chat_id"], 1)["title"] == "Gdzie jest moja paczka 1002?"  # tytuł nie zmienia się po 1. turze
    assert chats.list_chats(1)[0]["chat_id"] == a["chat_id"]  # ostatnio aktualizowany pierwszy
    chats.record_turn(b["chat_id"], 1, "x" * 100, "ok")
    assert chats.get(b["chat_id"], 1)["title"].endswith("…")


def test_fts_odmiana_i_izolacja(chats):
    a = chats.create(1)
    chats.record_turn(a["chat_id"], 1, "Gdzie jest paczka z klawiaturą?", "Paczka jest w sortowni.")
    j = chats.create(2)
    chats.record_turn(j["chat_id"], 2, "Mam problem z paczką od kuriera", "Sprawdzę.")
    wyniki = chats.search(ANNA, "co z moją paczce")
    assert wyniki and all(w["user_id"] == 1 for w in wyniki)  # odmiana "paczce" ~ "paczka", tylko własne
    assert chats.search(ANNA, "kurier") == []  # cudza rozmowa niewidoczna
    assert chats.search(ANNA, "paczka", exclude_chat_id=a["chat_id"]) == []
    assert {w["user_id"] for w in chats.search(EMP1, "paczka")} == {1, 2}  # pracownik widzi wszystkich
    assert {w["user_id"] for w in chats.search(EMP1, "paczka", user_id=2)} == {2}
    assert len(chats.search(EMP1, "paczka", limit=1, offset=1)) == 1
    with pytest.raises(PermissionDenied):
        chats.search(JAN, "paczka", user_id=1)


def test_fts_query_bezpieczne():
    assert fts_query("a? !!") is None
    assert '"' not in fts_query('zwrot" OR *').replace('"zwro"*', "").replace('"or"*', "")


def test_fakty_zapis_odczyt(chats):
    chat = chats.create(1)
    assert chats.load_facts(chat["chat_id"]) == {}
    chats.save_facts(chat["chat_id"], {"active_order_id": 1006})
    assert chats.load_facts(chat["chat_id"])["active_order_id"] == 1006


def test_sesje_logowania_trwale(db):
    token = AuthService(db).create(1)
    assert AuthService(db).get_user_id(token) == 1  # nowa instancja = "restart"
    AuthService(db).delete(token)
    assert AuthService(db).get_user_id(token) is None
