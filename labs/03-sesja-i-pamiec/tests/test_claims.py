#!/usr/bin/env python3

import pytest

from rbac import PermissionDenied
from services.claims import ClaimError, ClaimService
from tests.conftest import ANNA, EMP1, EMP2, JAN


@pytest.fixture
def claims(db, orders) -> ClaimService:
    return ClaimService(db, orders)


def test_create_claim_walidacje(claims):
    assert claims.create_claim(ANNA, 1006, "zwrot", "nie pasuje")["status"] == "received"
    with pytest.raises(ClaimError) as dup:  # duplikat
        claims.create_claim(ANNA, 1006, "zwrot", "jeszcze raz")
    assert dup.value.code == "conflict"
    with pytest.raises(ClaimError):  # nie dostarczone
        claims.create_claim(ANNA, 1002, "zwrot", "x")
    with pytest.raises(ClaimError):  # poza oknem zwrotu
        claims.create_claim(JAN, 1004, "zwrot", "x")
    with pytest.raises(ClaimError) as other:  # cudze zamówienie
        claims.create_claim(ANNA, 1003, "zwrot", "x")
    assert other.value.code == "not_found"
    with pytest.raises(PermissionDenied):  # pracownik nie tworzy zgłoszeń
        claims.create_claim(EMP1, 1003, "zwrot", "x")


def test_sciezka_auto_accept_z_refundem_i_powiadomieniem(claims):
    claim = claims.create_claim(ANNA, 1006, "zwrot", "nie pasuje")  # 159 zł, w oknie
    claims.start_auto_review(claim["claim_id"])
    ok, _ = claims.check_auto_accept(claim)
    assert ok
    done = claims.auto_accept(claim["claim_id"], "reguły OK")
    assert done["status"] == "accepted" and done["refunded"] == 159.0
    assert [e["to_status"] for e in claims.get_claim(claim["claim_id"], ANNA)["events"]] == [
        "received", "auto_review", "accepted"]
    notes = claims.pending_notifications(1)
    assert len(notes) == 1 and "zaakceptowane" in notes[0]["text"]
    claims.mark_delivered([n["id"] for n in notes])
    assert claims.pending_notifications(1) == []


def test_reguly_nie_akceptuja_drogiego_zwrotu_ani_reklamacji(claims):
    drogi = claims.create_claim(JAN, 1003, "zwrot", "wada")  # 899 zł
    assert claims.check_auto_accept(drogi)[0] is False
    reklamacja = claims.get_claim("R-1", JAN)  # seed
    assert claims.check_auto_accept(reklamacja)[0] is False


def test_sciezka_z_czlowiekiem_i_blokada_przypisania(claims):
    claim = claims.create_claim(JAN, 1003, "zwrot", "wada")
    cid = claim["claim_id"]
    claims.start_auto_review(cid)
    gated = claims.to_human_gate(cid, {"recommendation": "accept", "reasoning": "ok", "flags": []})
    assert gated["status"] == "awaiting_human_review" and gated["recommendation"]["recommendation"] == "accept"
    with pytest.raises(ClaimError):  # nie można decydować bez przejęcia
        claims.decide(cid, EMP1, "accept")
    assert claims.take(cid, EMP1)["assignee_id"] == 101
    with pytest.raises(ClaimError) as blocked:  # e2 nie rozstrzygnie zgłoszenia e1
        claims.decide(cid, EMP2, "accept")
    assert blocked.value.code == "conflict"
    with pytest.raises(ClaimError):  # odrzucenie wymaga powodu
        claims.decide(cid, EMP1, "reject", "")
    done = claims.decide(cid, EMP1, "accept", "ok")
    assert done["status"] == "accepted" and done["refunded"] == 899.0
    with pytest.raises(ClaimError):  # stan końcowy
        claims.decide(cid, EMP1, "reject", "za późno")


def test_klient_nie_moze_przejmowac_ani_widziec_cudzych(claims):
    with pytest.raises(PermissionDenied):
        claims.take("R-1", JAN)
    with pytest.raises(ClaimError):
        claims.get_claim("R-1", ANNA)  # R-1 należy do Jana
    assert claims.get_claim("R-1", JAN)["claim_id"] == "R-1"
    assert [c["claim_id"] for c in claims.list_claims(ANNA)] == []
    assert [c["claim_id"] for c in claims.list_claims(EMP1, status="awaiting_human_review")] == ["R-1"]
    assert claims.list_claims(EMP1, user_id=1) == []


def test_niedozwolone_przejscie(claims):
    with pytest.raises(ClaimError):
        claims.transition("R-1", "accepted", "test")  # awaiting -> accepted jest zabronione
