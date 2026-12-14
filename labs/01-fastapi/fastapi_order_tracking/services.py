#!/usr/bin/env python3

# Przykładowe dane - w prawdziwym systemie pochodziłyby z bazy lub API sklepu.
USERS = {
    1: {"user_id": 1, "name": "Anna Kowalska", "email": "anna.kowalska@example.com"},
    2: {"user_id": 2, "name": "Jan Nowak", "email": "jan.nowak@example.com"},
}

ORDERS = {
    1001: {
        "order_id": 1001,
        "user_id": 1,
        "status": "w realizacji",
        "tracking_id": None,
    },
    1002: {
        "order_id": 1002,
        "user_id": 1,
        "status": "wysłane",
        "tracking_id": "PL123456789",
    },
    1003: {
        "order_id": 1003,
        "user_id": 2,
        "status": "dostarczone",
        "tracking_id": "PL987654321",
    },
}

TRACKING = {
    "PL123456789": {
        "carrier": "InPost",
        "location": "Sortownia Warszawa",
        "eta": "jutro",
    },
    "PL987654321": {"carrier": "DPD", "location": "Odbiorca", "eta": "dostarczone"},
}


class UserRepository:
    """Konta użytkowników. Dane przychodzą przez konstruktor (domyślnie przykładowe)."""

    def __init__(self, users: dict[int, dict] | None = None) -> None:
        self._users = USERS if users is None else users

    def get(self, user_id: int) -> dict | None:
        return self._users.get(user_id)

    def list(self) -> list[dict]:
        return list(self._users.values())


class OrderService:
    """Logika zamówień i przesyłek z kontrolą własności. Dane przez konstruktor."""

    def __init__(
        self,
        orders: dict[int, dict] | None = None,
        tracking: dict[str, dict] | None = None,
    ) -> None:
        self._orders = ORDERS if orders is None else orders
        self._tracking = TRACKING if tracking is None else tracking

    def get_order(self, order_id: int, user_id: int) -> dict:
        order = self._orders.get(order_id)
        # Cudze zamówienie zwracamy jak nieistniejące - nie ujawniamy, że istnieje.
        if order is None or order["user_id"] != user_id:
            return {"error": f"Nie znaleziono zamówienia {order_id}"}
        return order

    def get_user_orders(self, user_id: int) -> list[dict]:
        return [order for order in self._orders.values() if order["user_id"] == user_id]

    def get_tracking(self, tracking_id: str, user_id: int) -> dict:
        # Przesyłka jest dostępna tylko, jeśli należy do zamówienia użytkownika.
        owns_tracking = any(
            order["tracking_id"] == tracking_id and order["user_id"] == user_id
            for order in self._orders.values()
        )
        if not owns_tracking or tracking_id not in self._tracking:
            return {"error": f"Nie znaleziono przesyłki {tracking_id}"}
        return self._tracking[tracking_id]
