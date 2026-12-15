#!/usr/bin/env python3

import pytest

from db import Database
from rbac import PermissionDenied
from tests.conftest import ANNA, EMP1, JAN


def test_init_jest_idempotentne(db: Database):
    db.init()
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0] == 1  # seed tylko raz


def test_prefs_domyslne_i_zmiana(prefs):
    assert prefs.get(1)["lang"] == "pl"
    prefs.update(1, lang="en", tone=None)
    assert prefs.get(1)["lang"] == "en"
    assert prefs.get(1)["tone"] == "swobodny"  # None = bez zmiany
    assert prefs.get(2)["lang"] == "pl"  # inny użytkownik bez zmian


def test_prefs_walidacja(prefs):
    with pytest.raises(ValueError):
        prefs.update(1, lang="de")
    with pytest.raises(ValueError):
        prefs.update(1, kolor="czerwony")


def test_profil_laczy_konto_i_prefs(users, prefs):
    prefs.update(1, lang="en")
    user = users.get_user(1)
    assert user["name"] == "Anna Kowalska" and user["role"] == "customer" and user["lang"] == "en"
    assert users.get_user(999) is None


def test_klient_nie_widzi_cudzego_zamowienia(orders):
    assert "error" in orders.get_order(1003, ANNA)  # zamówienie Jana
    assert orders.get_order(1006, ANNA)["item"] == "Powerbank 20000 mAh"


def test_pracownik_widzi_zamowienia_klienta(orders):
    assert orders.get_order(1003, EMP1)["user_id"] == 2
    assert [o["order_id"] for o in orders.get_user_orders(EMP1, user_id=2)] == [1003, 1004]
    assert len(orders.get_user_orders(EMP1, user_id=2, limit=1, offset=1)) == 1


def test_klient_nie_listuje_cudzych_zamowien(orders):
    with pytest.raises(PermissionDenied):
        orders.get_user_orders(ANNA, user_id=2)


def test_tracking_wlasnosc(orders):
    assert orders.get_tracking("PL123456789", ANNA)["carrier"] == "InPost"
    assert "error" in orders.get_tracking("PL123456789", JAN)
