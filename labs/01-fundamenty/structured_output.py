#!/usr/bin/env python3

import json
import logging
import os
from typing import Literal

# SDK domyślnie ukrywa treść błędów parsowania (dane modelu). Ustawiamy to PRZED importem agents,
# żeby zobaczyć pełne komunikaty walidacji Pydantic. Zmienna jest czytana tylko przy imporcie.
os.environ.setdefault("OPENAI_AGENTS_DONT_LOG_MODEL_DATA", "0")

from agents import Agent, AgentOutputSchema, RunConfig, Runner
from agents.exceptions import ModelBehaviorError
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

# Walidacja poza Runnerem nie ma aktywnego spana tracingu - wyciszamy zbędny komunikat SDK.
logging.getLogger("openai.agents").setLevel(logging.CRITICAL)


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
    - tickets: reklamacje - uszkodzony, wadliwy lub niedziałający produkt,
    - faqs: ogólne pytania o zasady sklepu (zwroty, płatności, dostawa), bez konkretnego zamówienia.

    Nie zgaduj numeru zamówienia - jeśli klient go nie podał, zwróć order_id = null.
    Priorytet "high" ustaw tylko wtedy, gdy zgłoszenie jest pilne lub blokuje klienta.
    W polu description zapisz krótkie streszczenie problemu.
    """,
    # Runner zwraca obiekt Ticket zamiast swobodnego tekstu.
    output_type=Ticket,
)

# Reprezentacja Ticket, którą dostaje model: schemat JSON wysyłany w response_format
# (to samo, co Agent buduje wewnętrznie z output_type=Ticket).
output_schema = AgentOutputSchema(Ticket)
print("--- Schemat wyjścia widziany przez model ---")
print("Nazwa:", output_schema.name())
print("Tryb strict:", output_schema.is_strict_json_schema())
print(json.dumps(output_schema.json_schema(), indent=2, ensure_ascii=False))
print()

# Błędy parsowania: ten sam walidator, który Runner stosuje do odpowiedzi modelu.
print("--- Przykładowe błędy parsowania ---")
for bad_json in [
    '{"category": "billing", "priority": "normal", "order_id": null, "description": "x"}',
    '{"category": "faq", "priority": "normal", "order_id": "abc", "description": "x"}',
    '{"category": "faq"}',
    "to nie jest JSON",
]:
    try:
        output_schema.validate_json(bad_json)
    except ModelBehaviorError as error:
        print(f"{bad_json}\n  -> {error}\n")

for fixture in TICKETS:
    print(f"User: {fixture['text']}")

    try:
        result = Runner.run_sync(
            agent,
            fixture["text"],
            run_config=RunConfig(tracing_disabled=True),
        )
    except ModelBehaviorError as error:
        # Model zwrócił odpowiedź niezgodną ze schematem Ticket.
        print(f"Błąd parsowania: {error}\n")
        continue

    ticket = result.final_output
    # Surowy JSON zwrócony przez model, zanim Runner zamienił go na Ticket.
    print("Surowa odpowiedź modelu:", result.raw_responses[-1].output[-1].content[0].text)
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
print("\n--- Elementy rozmowy ---")
print(json.dumps(result.to_input_list(), indent=2, ensure_ascii=False))
