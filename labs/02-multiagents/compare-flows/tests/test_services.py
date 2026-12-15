#!/usr/bin/env python3

from services.claims import ClaimService
from services.faq import FaqService
from services.orders import OrderService
from services.users import UserService


def make_claims() -> ClaimService:
    return ClaimService(OrderService())


def test_user_service():
    assert UserService().get_user(1)["name"] == "Anna Kowalska"
    assert UserService().get_user(99) is None


def test_orders_ownership():
    orders = OrderService()
    assert orders.get_order(1002, 1)["tracking_id"] == "PL123456789"
    # cudze zamówienie wygląda jak nieistniejące
    assert "error" in orders.get_order(1003, 1)
    assert orders.get_user_orders(3) == []
    assert {o["order_id"] for o in orders.get_user_orders(1)} == {1001, 1002, 1005, 1006}


def test_tracking_ownership():
    orders = OrderService()
    assert orders.get_tracking("PL123456789", 1)["carrier"] == "InPost"
    assert "error" in orders.get_tracking("PL123456789", 2)
    assert "error" in orders.get_tracking("PL000000000", 1)


def test_faq_search():
    faq = FaqService()
    assert "14 dni" in faq.search("Ile mam dni na zwrot?")[0]["text"]
    assert "2 lata" in faq.search("jak złożyć reklamację")[0]["text"]
    assert "7 dni roboczych" in " ".join(r["text"] for r in faq.search("kiedy dostanę pieniądze za zwrot"))
    assert faq.search("jaka jutro pogoda") == []


def test_create_return_in_window():
    claims = make_claims()
    claim = claims.create_claim(1, 1006, "zwrot", "nie pasuje")
    assert claim["claim_id"] == "R-2" and claim["status"] == "przyjęty"
    assert claims.get_user_claims(1) == [claim]


def test_return_outside_window_rejected():
    assert "Minął termin" in make_claims().create_claim(2, 1004, "zwrot", "x")["error"]


def test_complaint_outside_return_window_allowed_but_duplicate_rejected():
    claims = make_claims()
    # R-1 (reklamacja do 1004) istnieje w fixtures
    assert "już istnieje" in claims.create_claim(2, 1004, "reklamacja", "x")["error"]
    assert claims.create_claim(2, 1003, "reklamacja", "pęknięty ekran")["kind"] == "reklamacja"


def test_claim_not_delivered_or_foreign():
    claims = make_claims()
    assert "nie zostało dostarczone" in claims.create_claim(1, 1002, "zwrot", "x")["error"]
    assert "Nie znaleziono" in claims.create_claim(1, 1003, "zwrot", "x")["error"]


def test_refund_flow():
    claims = make_claims()
    claim = claims.create_claim(1, 1006, "zwrot", "nie pasuje")
    result = claims.refund(1, claim["claim_id"])
    assert result["refunded"] == 159.00
    assert "rozliczone" in claims.refund(1, claim["claim_id"])["error"]  # drugi zwrot odrzucony


def test_refund_rules():
    claims = make_claims()
    assert "Nie znaleziono" in claims.refund(1, "R-1")["error"]  # cudze zgłoszenie
    assert "tylko zgłoszeń typu 'zwrot'" in claims.refund(2, "R-1")["error"]


def test_state_is_isolated_between_instances():
    a, b = make_claims(), make_claims()
    a.create_claim(1, 1006, "zwrot", "x")
    assert b.get_user_claims(1) == []
