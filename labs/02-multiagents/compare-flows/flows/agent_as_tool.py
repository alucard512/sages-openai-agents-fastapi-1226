#!/usr/bin/env python3

from agents import Agent, ModelSettings

from flows.result import FlowResult, run_turns
from shop_agents.base import MODEL, instructions
from shop_agents.claims import make_claims
from shop_agents.context import UserContext
from shop_agents.faq import make_faq
from shop_agents.orders import make_orders

# Triage jest "managerem": specjaliści to jego narzędzia, a odpowiedź końcową pisze on sam.
TRIAGE = """Jesteś agentem obsługi klienta sklepu internetowego. Masz do dyspozycji specjalistów jako narzędzia:
- check_orders - status zamówień i dostaw,
- check_policy_rules - zasady i terminy sklepu (zwroty, reklamacje, dostawa, płatności) - także ogólne pytania
  typu "ile trwa zwrot środków",
- handle_claims - TYLKO gdy klient chce coś zgłosić lub wykonać: złożyć reklamację lub zwrot do konkretnego
  zamówienia albo wypłacić zwrot pieniędzy.
Specjalista widzi TYLKO to, co mu przekażesz w wejściu - podawaj pełny kontekst (numery zamówień i zgłoszeń,
powód podany przez klienta - dosłownie, np. "nie pasuje" - a także jego wyraźne potwierdzenie, jeśli je wyraził).
Używaj tylko tych narzędzi, które są potrzebne (np. do zwrotu lub reklamacji wystarczy handle_claims).
Gdy pytanie dotyczy kilku tematów, skorzystaj ze wszystkich potrzebnych narzędzi i połącz wyniki w jedną
odpowiedź. Nie dopytuj klienta o potwierdzenie samego zgłoszenia reklamacji lub zwrotu - prośba klienta wystarcza.
Jeśli handle_claims prosi o potwierdzenie wypłaty zwrotu pieniędzy, przekaż to pytanie klientowi.
Jeśli pytanie jest niejasne, dopytaj klienta jednym krótkim pytaniem. Jeśli nie dotyczy sklepu, grzecznie odmów."""

# Mapa narzędzi-agentów na nazwy agentów (do ścieżki w FlowResult).
TOOL_TO_AGENT = {"check_orders": "orders", "check_policy_rules": "faq", "handle_claims": "claims"}


async def run(
    turns: list[str],
    ctx: UserContext,
    parallel_tool_calls: bool = False,  # True = model może wywołać kilku specjalistów naraz
) -> FlowResult:
    triage = Agent(
        name="triage",
        instructions=instructions(TRIAGE),
        tools=[
            make_orders().as_tool("check_orders", "Status zamówień i dostaw"),
            make_faq().as_tool("check_policy_rules", "Zasady zamówień i zwrotów"),
            make_claims().as_tool("handle_claims", "Reklamacje i zwroty pieniędzy"),
        ],
        model_settings=ModelSettings(parallel_tool_calls=parallel_tool_calls),
        model=MODEL,
    )
    return await run_turns(triage, turns, ctx, tool_to_agent=TOOL_TO_AGENT)
