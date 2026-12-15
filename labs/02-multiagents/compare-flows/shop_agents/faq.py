#!/usr/bin/env python3

from agents import Agent

from shop_agents.base import MODEL, instructions
from shop_agents.tools import search_rules

DESCRIPTION = "Zasady zamówień i zwrotów"

BASE = """Jesteś agentem FAQ sklepu internetowego. Odpowiadasz po polsku, krótko i konkretnie.
Odpowiadasz na pytania o ZASADY (zwroty, reklamacje, dostawa, płatności, anulowanie) wyłącznie na podstawie
wyników narzędzia search_rules - zawsze je wywołaj i cytuj dokładne liczby i terminy z wyniku.
Jeśli narzędzie nic nie zwróci, powiedz, że nie masz takiej informacji.
Nie sprawdzasz statusów zamówień i nie przyjmujesz zgłoszeń."""


def make_faq(extra: str = "", handoff_description: str = DESCRIPTION) -> Agent:
    return Agent(
        name="faq",
        instructions=instructions(BASE, extra),
        handoff_description=handoff_description,
        tools=[search_rules],
        model=MODEL,
    )
