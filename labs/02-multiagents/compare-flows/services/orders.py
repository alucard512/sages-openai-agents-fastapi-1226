#!/usr/bin/env python3

import copy

from services.fixtures import ORDERS, TRACKING


class OrderService:
    """Zamówienia i przesyłki z kontrolą własności."""

    def __init__(
        self,
        orders: dict[int, dict] | None = None,
        tracking: dict[str, dict] | None = None,
    ) -> None:
        self._orders = copy.deepcopy(ORDERS) if orders is None else orders
        self._tracking = copy.deepcopy(TRACKING) if tracking is None else tracking

    def get_order(self, order_id: int, user_id: int) -> dict:
        order = self._orders.get(order_id)
        # Cudze zamówienie zwracamy jak nieistniejące - nie ujawniamy, że istnieje.
        if order is None or order["user_id"] != user_id:
            return {"error": f"Nie znaleziono zamówienia {order_id}"}
        return order

    def get_user_orders(self, user_id: int) -> list[dict]:
        return [o for o in self._orders.values() if o["user_id"] == user_id]

    def get_tracking(self, tracking_id: str, user_id: int) -> dict:
        owns = any(
            o["tracking_id"] == tracking_id and o["user_id"] == user_id
            for o in self._orders.values()
        )
        if not owns or tracking_id not in self._tracking:
            return {"error": f"Nie znaleziono przesyłki {tracking_id}"}
        return self._tracking[tracking_id]
