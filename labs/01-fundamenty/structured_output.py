#!/usr/bin/env python3

import json
import os
from typing import Literal

from agents import Agent, RunConfig, Runner
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()


class Ticket(BaseModel):
    category: Literal["orders", "claims", "faq"]
    priority: Literal["normal", "high"]
    order_id: int | None
    description: str


# Mini baza fixtur - w prawdziwym systemie pochodziłaby z bazy lub API sklepu.
ORDERS = {
    123: {"order_id": 123, "product": 'Monitor 27"'},
    456: {"order_id": 456, "product": "Słuchawki bezprzewodowe"},
    789: {"order_id": 789, "product": "Klawiatura mechaniczna"},
}

# Zgłoszenia klientów wraz z oczekiwaną klasyfikacją (do porównania z wynikiem agenta).
TICKETS = [
    {
        "text": "Monitor z zamówienia 123 ma pęknięty ekran.",
        "expected_order_id": 123,
        "expected_category": "claims",
    },
    {
        "text": "Gdzie jest moja paczka z zamówienia 456? Czekam już tydzień.",
        "expected_order_id": 456,
        "expected_category": "orders",
    },
    {
        "text": "PILNE! Klawiatura z zamówienia 789 nie działa, a jutro mam prezentację.",
        "expected_order_id": 789,
        "expected_category": "claims",
    },
    {
        "text": "Ile dni mam na zwrot towaru kupionego w sklepie?",
        "expected_order_id": None,
        "expected_category": "faq",
    },
]


def compare_order(ticket: Ticket, expected_order_id: int | None) -> bool:
    """Sprawdza, czy numer zamówienia wyciągnięty przez agenta zgadza się z oczekiwanym."""
    return ticket.order_id == expected_order_id


agent = Agent(
    name="TicketClassifier",
    model=os.environ["OPENAI_MODEL"],
    instructions="""
    Klasyfikuj zgłoszenie klienta sklepu.

    Kategorie:
    - orders: pytania o status, realizację, wysyłkę i dostawę zamówienia,
    - claims: reklamacje - uszkodzony, wadliwy lub niedziałający produkt,
    - faq: ogólne pytania o zasady sklepu (zwroty, płatności, dostawa), bez konkretnego zamówienia.

    Nie zgaduj numeru zamówienia - jeśli klient go nie podał, zwróć order_id = null.
    Priorytet "high" ustaw tylko wtedy, gdy zgłoszenie jest pilne lub blokuje klienta.
    W polu description zapisz krótkie streszczenie problemu.
    """,
    # Runner zwraca obiekt Ticket zamiast swobodnego tekstu.
    output_type=Ticket,
)

for fixture in TICKETS:
    print(f"User: {fixture['text']}")

    result = Runner.run_sync(
        agent,
        fixture["text"],
        run_config=RunConfig(tracing_disabled=True),
    )

    ticket = result.final_output
    print(f"Typ wyniku: {type(ticket).__name__}")
    print(ticket.model_dump_json(indent=2))

    order = ORDERS.get(ticket.order_id)
    print("Produkt z bazy:", order["product"] if order else "brak zamówienia")
    print(
        "Zgodność kategorii:",
        ticket.category == fixture["expected_category"],
        f"(oczekiwano: {fixture['expected_category']})",
    )
    print("Zgodność numeru:", compare_order(ticket, fixture["expected_order_id"]))
    print()

# Odkomentuj, aby zobaczyć logi całej rozmowy (wejście, wywołania narzędzi, odpowiedzi) - ostatniego zgłoszenia:
# print("\n--- Elementy rozmowy ---")
# print(json.dumps(result.to_input_list(), indent=2, ensure_ascii=False))
