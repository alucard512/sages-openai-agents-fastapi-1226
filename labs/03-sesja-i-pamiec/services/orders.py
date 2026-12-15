#!/usr/bin/env python3

import copy

from rbac import Actor
from services.fixtures import ORDERS, TRACKING


class OrderService:
    """Zamówienia i przesyłki. Klient widzi tylko swoje, pracownik (orders:read_all) wszystkie."""

    def __init__(
        self,
        orders: dict[int, dict] | None = None,
        tracking: dict[str, dict] | None = None,
    ) -> None:
        self._orders = copy.deepcopy(ORDERS) if orders is None else orders
        self._tracking = copy.deepcopy(TRACKING) if tracking is None else tracking

    @staticmethod
    def _can_see(order: dict, actor: Actor) -> bool:
        return actor.can("orders:read_all") or (
            actor.can("orders:read_own") and order["user_id"] == actor.user_id
        )

    def get_order(self, order_id: int, actor: Actor) -> dict:
        order = self._orders.get(order_id)
        # Cudze zamówienie zwracamy jak nieistniejące - nie ujawniamy, że istnieje.
        if order is None or not self._can_see(order, actor):
            return {"error": f"Nie znaleziono zamówienia {order_id}"}
        return order

    def get_user_orders(
        self, actor: Actor, user_id: int | None = None, limit: int = 50, offset: int = 0
    ) -> list[dict]:
        """Własne zamówienia; inny user_id wymaga orders:read_all (PermissionDenied)."""
        target = actor.user_id if user_id is None else user_id
        if target != actor.user_id:
            actor.require("orders:read_all")
        orders = [o for o in self._orders.values() if o["user_id"] == target]
        return orders[offset: offset + limit]

    def get_tracking(self, tracking_id: str, actor: Actor) -> dict:
        owns = any(
            o["tracking_id"] == tracking_id and self._can_see(o, actor)
            for o in self._orders.values()
        )
        if not owns or tracking_id not in self._tracking:
            return {"error": f"Nie znaleziono przesyłki {tracking_id}"}
        return self._tracking[tracking_id]

