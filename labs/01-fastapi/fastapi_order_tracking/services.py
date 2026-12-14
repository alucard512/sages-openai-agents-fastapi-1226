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


def get_order_data(order_id: int, user_id: int) -> dict:
    order = ORDERS.get(order_id)
    # Cudze zamówienie zwracamy jak nieistniejące - nie ujawniamy, że istnieje.
    if order is None or order["user_id"] != user_id:
        return {"error": f"Nie znaleziono zamówienia {order_id}"}
    return order


def get_user_orders_data(user_id: int) -> list[dict]:
    return [order for order in ORDERS.values() if order["user_id"] == user_id]


def get_tracking_data(tracking_id: str, user_id: int) -> dict:
    # Przesyłka jest dostępna tylko, jeśli należy do zamówienia użytkownika.
    owns_tracking = any(
        order["tracking_id"] == tracking_id and order["user_id"] == user_id
        for order in ORDERS.values()
    )
    if not owns_tracking or tracking_id not in TRACKING:
        return {"error": f"Nie znaleziono przesyłki {tracking_id}"}
    return TRACKING[tracking_id]
