#!/usr/bin/env python3

import os

import pytest

os.environ.setdefault("OPENAI_MODEL", "test-model")  # agenci czytają model przy imporcie; testy nie wołają API

from db import Database
from rbac import Actor
from services.orders import OrderService
from services.prefs import PrefsService
from services.container import Services, build_services
from services.users import UserService
from shop_agents.turn import prepare_context


@pytest.fixture
def db(tmp_path) -> Database:
    """Świeża baza SQLite w katalogu tymczasowym - bez wspólnego stanu między testami."""
    database = Database(tmp_path / "test.db")
    database.init()
    return database


@pytest.fixture
def prefs(db) -> PrefsService:
    return PrefsService(db)


@pytest.fixture
def users(prefs) -> UserService:
    return UserService(prefs)


@pytest.fixture
def orders() -> OrderService:
    return OrderService()


ANNA = Actor(user_id=1, role="customer")
JAN = Actor(user_id=2, role="customer")
EMP1 = Actor(user_id=101, role="employee")
EMP2 = Actor(user_id=102, role="employee")


@pytest.fixture
def svc(db) -> Services:
    return build_services(db)


@pytest.fixture
def make_ctx(svc):
    """Kontekst aplikacji dla użytkownika (jak na początku tury w API)."""

    def make(user_id: int, chat_id: str | None = None):
        chat_id = chat_id or svc.chats.create(user_id)["chat_id"] if user_id < 100 else (chat_id or "staff-chat")
        return prepare_context(svc, svc.users.get_user(user_id), chat_id)

    return make


# --- serwer MCP (shop_mcp): fixtures współdzielone przez test_mcp_*.py ---
@pytest.fixture
def scheduled() -> list:
    return []  # zgłoszenia, dla których zaplanowano auto-review


@pytest.fixture
def shop(svc, scheduled):
    from tests.mcp_helpers import make_shop

    return make_shop(svc, scheduled)


@pytest.fixture
def server(shop):
    from shop_mcp.server import build_mcp_server

    return build_mcp_server(shop, http=False)
