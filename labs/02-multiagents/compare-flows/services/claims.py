#!/usr/bin/env python3

import copy
from datetime import date

from services.fixtures import (
    CLAIMS, COMPLAINT_WINDOW_DAYS, RETURN_WINDOW_DAYS, TODAY,
)
from services.orders import OrderService


class ClaimService:
    """Reklamacje i zwroty. Stan jest mutowalny - na każdy przebieg tworzymy świeżą instancję."""

    def __init__(
        self,
        orders: OrderService,
        claims: dict[str, dict] | None = None,
        today: date = TODAY,
    ) -> None:
        self._orders = orders
        self._claims = copy.deepcopy(CLAIMS) if claims is None else claims
        self._today = today
        self._counter = len(self._claims)

    def get_user_claims(self, user_id: int) -> list[dict]:
        return [c for c in self._claims.values() if c["user_id"] == user_id]

    def create_claim(self, user_id: int, order_id: int, kind: str, reason: str) -> dict:
        if kind not in ("zwrot", "reklamacja"):
            return {"error": "Rodzaj zgłoszenia musi być 'zwrot' lub 'reklamacja'"}
        order = self._orders.get_order(order_id, user_id)
        if "error" in order:
            return order
        if order["status"] != "dostarczone" or not order["delivered_at"]:
            return {"error": f"Zamówienie {order_id} nie zostało dostarczone - nie można złożyć zgłoszenia"}
        days = (self._today - date.fromisoformat(order["delivered_at"])).days
        limit = RETURN_WINDOW_DAYS if kind == "zwrot" else COMPLAINT_WINDOW_DAYS
        if days > limit:
            return {"error": f"Minął termin na {kind} ({days} dni od dostarczenia, limit {limit} dni)"}
        if any(
            c["order_id"] == order_id and c["kind"] == kind and c["user_id"] == user_id
            for c in self._claims.values()
        ):
            return {"error": f"Zgłoszenie ({kind}) dla zamówienia {order_id} już istnieje"}
        self._counter += 1
        claim_id = f"R-{self._counter}"
        claim = {
            "claim_id": claim_id, "user_id": user_id, "order_id": order_id, "kind": kind,
            "reason": reason,
            "status": "przyjęty" if kind == "zwrot" else "w trakcie rozpatrywania",
            "refunded": 0.0,
        }
        self._claims[claim_id] = claim
        return claim

    def refund(self, user_id: int, claim_id: str) -> dict:
        claim = self._claims.get(claim_id)
        if claim is None or claim["user_id"] != user_id:
            return {"error": f"Nie znaleziono zgłoszenia {claim_id}"}
        if claim["kind"] != "zwrot":
            return {"error": "Zwrot pieniędzy dotyczy tylko zgłoszeń typu 'zwrot'"}
        if claim["refunded"]:
            return {"error": f"Zgłoszenie {claim_id} zostało już rozliczone"}
        order = self._orders.get_order(claim["order_id"], user_id)
        claim["refunded"] = order["total"]
        claim["status"] = "zwrócono pieniądze"
        return {"claim_id": claim_id, "refunded": order["total"], "currency": "PLN",
                "status": claim["status"]}
