#!/usr/bin/env python3

import os

from agents import Agent, Runner
from dotenv import load_dotenv

load_dotenv()

agent = Agent(
    name="Support",
    model=os.environ["OPENAI_MODEL"],
    instructions="""
    Pomagaj klientom sklepu.
    """,
)

messages = [
    "Cześć! Mam na imię Ania i szukam prezentu dla miłośnika kawy.",
    "Mój budżet to 100 zł. Co możesz mi zaproponować?",
    "Przypomnij, jak mam na imię i jaki jest mój budżet?",
]

# Historia jest przechowywana w pamięci programu i przekazywana przy każdej turze.
history = []

for message in messages:
    print(f"Klient: {message}")
    history.append({"role": "user", "content": message})

    result = Runner.run_sync(agent, history)
    print(f"Agent: {result.final_output}\n")

    # Zachowaj pełną historię wejścia oraz elementy wygenerowane przez agenta.
    history = result.to_input_list()
