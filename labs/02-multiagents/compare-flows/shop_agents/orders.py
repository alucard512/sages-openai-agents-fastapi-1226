#!/usr/bin/env python3

from agents import Agent

from shop_agents.base import MODEL, instructions
from shop_agents.tools import get_order, get_tracking, get_user_orders

DESCRIPTION = "Status zamówień i dostaw"

BASE = """Jesteś agentem obsługi zamówień w sklepie internetowym. Odpowiadasz po polsku, krótko i konkretnie.
Sprawdzasz statusy zamówień i przesyłek wyłącznie za pomocą narzędzi - nie zgaduj danych.
Jeśli klient nie poda numeru zamówienia, pobierz listę jego zamówień.
Zajmujesz się TYLKO statusem zamówień i dostaw. Pytań o zasady sklepu, reklamacji i zwrotów nie obsługujesz
- nie odpowiadaj na nie i nie zgaduj."""


def make_orders(extra: str = "", handoff_description: str = DESCRIPTION) -> Agent:
    """Zwraca NOWEGO agenta (workflow mutują handoffs, więc nie współdzielimy instancji)."""
    return Agent(
        name="orders",
        instructions=instructions(BASE, extra),
        handoff_description=handoff_description,
        tools=[get_user_orders, get_order, get_tracking],
        model=MODEL,
    )
