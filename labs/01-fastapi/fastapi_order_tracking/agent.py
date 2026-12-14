#!/usr/bin/env python3

import json  # noqa: F401 - używane po odkomentowaniu logów na końcu AgentRunner.run
from typing import Protocol

from agents import Agent, Model, RunConfig, Runner
from dotenv import load_dotenv

from services import OrderService
from tools import TOOLS, UserContext

load_dotenv()


class ChatAgent(Protocol):
    """Interfejs, od którego zależy API - w testach wystarczy podstawić fałszywą implementację."""

    async def run(self, user: dict, history: list) -> tuple[str, list]: ...


def build_agent(user: dict, model: str | Model) -> Agent[UserContext]:
    return Agent[UserContext](
        name="Support",
        model=model,
        instructions=f"""
        Pomagaj klientom sklepu.

        Do sprawdzania statusu zamówienia i przesyłki używaj dostępnych narzędzi.
        Nie zgaduj - jeśli narzędzie zwróci błąd, poinformuj o tym klienta.

        Nie zgaduj ani nie wymyślaj kodów, numerów i identyfikatorów (np. tracking_id), których nie
        dostałeś w instrukcji ani jako wynik narzędzia. Jeśli potrzebujesz takiej wartości, najpierw
        wywołaj narzędzie, które ją zwraca, poczekaj na jego wynik i dopiero wtedy użyj jej w kolejnym wywołaniu.

        Aktualny użytkownik (klient, z którym rozmawiasz):
        - imię i nazwisko: {user["name"]}

        Dostęp do cudzych danych blokują same narzędzia - jeśli zwrócą błąd, poinformuj o tym klienta.
        """,
        tools=TOOLS,
    )


class AgentRunner:
    """Prawdziwy agent (OpenAI Agents SDK). Model i serwisy dostaje z zewnątrz (konstruktor)."""

    def __init__(self, model: str | Model, orders: OrderService) -> None:
        self._model = model
        self._orders = orders

    async def run(self, user: dict, history: list) -> tuple[str, list]:
        """Uruchamia agenta dla użytkownika i zwraca (odpowiedź, zaktualizowana historia)."""
        result = await Runner.run(
            build_agent(user, self._model),
            history,
            # Model nie widzi kontekstu - tylko narzędzia.
            context=UserContext(
                user_id=user["user_id"], email=user["email"], orders=self._orders
            ),
            # Tag użytkownika w śladzie - dziedziczą go wszystkie spany (też wywołania modelu),
            # a centralny procesor z tracing.py odczytuje go z span.trace_metadata.
            run_config=RunConfig(
                workflow_name="Order support",
                trace_metadata={"user_id": str(user["user_id"])},
            ),
        )

        # Odkomentuj, aby zobaczyć logi całej rozmowy (wejście, wywołania narzędzi, odpowiedzi):
        # print("\n--- Elementy rozmowy ---")
        # print(json.dumps(result.to_input_list(), indent=2, ensure_ascii=False))

        return str(result.final_output), result.to_input_list()
