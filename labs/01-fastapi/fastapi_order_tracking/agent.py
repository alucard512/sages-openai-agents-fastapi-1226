#!/usr/bin/env python3

import json  # noqa: F401 - używane po odkomentowaniu logów na końcu run_agent
import os

from agents import Agent, Runner
from dotenv import load_dotenv

from tools import TOOLS, UserContext

load_dotenv()


def build_agent(user: dict) -> Agent[UserContext]:
    return Agent[UserContext](
        name="Support",
        model=os.environ["OPENAI_MODEL"],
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


async def run_agent(user: dict, history: list) -> tuple[str, list]:
    """Uruchamia agenta dla użytkownika i zwraca (odpowiedź, zaktualizowana historia)."""
    result = await Runner.run(
        build_agent(user),
        history,
        # Model nie widzi kontekstu - tylko narzędzia.
        context=UserContext(user_id=user["user_id"], email=user["email"]),
    )

    # Odkomentuj, aby zobaczyć logi całej rozmowy (wejście, wywołania narzędzi, odpowiedzi):
    # print("\n--- Elementy rozmowy ---")
    # print(json.dumps(result.to_input_list(), indent=2, ensure_ascii=False))

    return str(result.final_output), result.to_input_list()
