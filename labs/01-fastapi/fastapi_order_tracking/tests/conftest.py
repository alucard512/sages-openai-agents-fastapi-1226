#!/usr/bin/env python3

import pytest
from fastapi.testclient import TestClient

from app import create_app
from deps import (
    get_agent_runner,
    get_auth_sessions,
    get_histories,
    get_order_service,
    get_user_repo,
)
from services import OrderService, UserRepository
from session import AuthSessionStore, HistoryStore

# Małe dane testowe, niezależne od przykładowych danych aplikacji.
TEST_USERS = {
    1: {"user_id": 1, "name": "Test Jeden", "email": "jeden@example.com"},
    2: {"user_id": 2, "name": "Test Dwa", "email": "dwa@example.com"},
}
TEST_ORDERS = {
    1: {"order_id": 1, "user_id": 1, "status": "wysłane", "tracking_id": "PL000000001"},
    2: {"order_id": 2, "user_id": 2, "status": "dostarczone", "tracking_id": "PL000000002"},
}
TEST_TRACKING = {
    "PL000000001": {"carrier": "InPost", "location": "Magazyn", "eta": "jutro"},
    "PL000000002": {"carrier": "DPD", "location": "Odbiorca", "eta": "dostarczone"},
}


class FakeAgent:
    """Fałszywy agent: bez sieci i modelu. Zapamiętuje wywołania, opcjonalnie wolny lub zepsuty."""

    def __init__(self, reply: str = "odpowiedź testowa") -> None:
        self.reply = reply
        self.calls: list[tuple[dict, list]] = []
        self.error: Exception | None = None

    async def run(self, user: dict, history: list) -> tuple[str, list]:
        self.calls.append((user, history))
        if self.error:
            raise self.error
        return self.reply, [*history, {"role": "assistant", "content": self.reply}]


@pytest.fixture
def users() -> UserRepository:
    return UserRepository(TEST_USERS)


@pytest.fixture
def orders() -> OrderService:
    return OrderService(TEST_ORDERS, TEST_TRACKING)


@pytest.fixture
def auth_sessions() -> AuthSessionStore:
    return AuthSessionStore()


@pytest.fixture
def histories() -> HistoryStore:
    return HistoryStore()


@pytest.fixture
def agent() -> FakeAgent:
    return FakeAgent()


@pytest.fixture
def client(users, orders, auth_sessions, histories, agent) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_user_repo] = lambda: users
    app.dependency_overrides[get_order_service] = lambda: orders
    app.dependency_overrides[get_auth_sessions] = lambda: auth_sessions
    app.dependency_overrides[get_histories] = lambda: histories
    app.dependency_overrides[get_agent_runner] = lambda: agent
    return TestClient(app)


@pytest.fixture
def logged_in(client) -> TestClient:
    """Klient zalogowany jako użytkownik 1 (ciasteczko sesji trzyma TestClient)."""
    assert client.post("/login", json={"user_id": 1}).status_code == 200
    return client
