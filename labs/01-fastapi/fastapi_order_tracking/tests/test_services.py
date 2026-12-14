#!/usr/bin/env python3

def test_get_order_owner(orders):
    assert orders.get_order(1, user_id=1)["status"] == "wysłane"


def test_get_order_foreign_looks_missing(orders):
    # Cudze zamówienie wygląda tak samo jak nieistniejące.
    assert orders.get_order(2, user_id=1) == {"error": "Nie znaleziono zamówienia 2"}
    assert orders.get_order(999, user_id=1) == {"error": "Nie znaleziono zamówienia 999"}


def test_get_user_orders_only_own(orders):
    assert [o["order_id"] for o in orders.get_user_orders(1)] == [1]


def test_get_tracking_owner(orders):
    assert orders.get_tracking("PL000000001", user_id=1)["carrier"] == "InPost"


def test_get_tracking_foreign(orders):
    assert "error" in orders.get_tracking("PL000000002", user_id=1)


def test_get_tracking_unknown(orders):
    assert "error" in orders.get_tracking("PL999999999", user_id=1)


def test_user_repository(users):
    assert users.get(1)["name"] == "Test Jeden"
    assert users.get(99) is None
    assert len(users.list()) == 2
