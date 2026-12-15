#!/usr/bin/env python3

from agents import Agent, RunConfig, handoff

from flows.result import FlowResult, run_turns
from shop_agents.base import MODEL, instructions
from shop_agents.claims import make_claims
from shop_agents.context import UserContext
from shop_agents.faq import make_faq
from shop_agents.orders import make_orders

# Triage jest celowo NAIWNY: wybiera jednego specjalistę i oddaje mu rozmowę.
# Pytanie wielotematowe (np. status paczki + zasady zwrotu) obsłuży więc tylko jeden agent
# i drugi temat zginie - właśnie to mają wykryć evale.
TRIAGE = """Jesteś agentem triage w sklepie internetowym. Nie odpowiadasz sam na pytania merytoryczne.
Wybierz specjalistę najlepiej pasującego do pytania klienta i przekaż mu rozmowę:
- orders - status zamówień i dostaw,
- faq - zasady i terminy sklepu (zwroty, reklamacje, dostawa, płatności) - także ogólne pytania typu "ile trwa zwrot środków",
- claims - TYLKO gdy klient chce coś zgłosić lub wykonać: złożyć reklamację lub zwrot do konkretnego zamówienia
  albo wypłacić zwrot pieniędzy.
Jeśli pytanie jest niejasne, dopytaj klienta jednym krótkim pytaniem (bez przekazywania).
Jeśli pytanie nie dotyczy sklepu, grzecznie odmów."""

# Dopisek dla triage, gdy specjaliści mogą oddać mu rozmowę.
TRIAGE_BACK = """Rozmowa może do Ciebie wrócić od specjalisty z pytaniem, którego on nie obsługuje. Przekaż wtedy
rozmowę do INNEGO specjalisty, właściwego dla tematu, który jeszcze nie został załatwiony (nigdy nie
przekazuj rozmowy z powrotem temu specjaliście, który właśnie Ci ją oddał - on już zrobił swoją część)."""

# Dopisek dla specjalistów, gdy mogą wrócić do triage.
BACK = """Jeśli klient zadaje pytanie spoza Twojego zakresu albo zmienia temat, przekaż rozmowę z powrotem
do agenta triage (zamiast odpowiadać lub odmawiać). Najpierw odpowiedz na to, co należy do Ciebie.
Nie zapowiadaj przekazania słowami - wywołaj narzędzie przekazania do triage."""


async def run(
    turns: list[str],
    ctx: UserContext,
    back_to_triage: bool = False,  # specjaliści mogą oddać rozmowę z powrotem do triage
    nest_history: bool = False,  # True = historia przekazana dalej jako streszczenie (RunConfig)
) -> FlowResult:
    extra = BACK if back_to_triage else ""
    orders, faq, claims = make_orders(extra), make_faq(extra), make_claims(extra)

    triage = Agent(
        name="triage",
        instructions=instructions(TRIAGE, TRIAGE_BACK if back_to_triage else ""),
        handoffs=[
            handoff(orders, tool_description_override="Status zamówień i dostaw"),
            handoff(faq, tool_description_override="Zasady zamówień i zwrotów"),
            handoff(claims, tool_description_override="Reklamacje i zwroty pieniędzy"),
        ],
        model=MODEL,
    )
    if back_to_triage:
        # Zależność cykliczna: triage zna specjalistów, więc powrót dopinamy po utworzeniu agentów.
        for specialist in (orders, faq, claims):
            specialist.handoffs.append(
                handoff(triage, tool_description_override="Powrót do triage, gdy temat jest poza zakresem")
            )

    config = RunConfig(nest_handoff_history=nest_history)
    return await run_turns(triage, turns, ctx, run_config=config)
