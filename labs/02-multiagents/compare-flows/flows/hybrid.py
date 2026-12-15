#!/usr/bin/env python3

from agents import Agent, RunConfig, handoff

from flows.result import FlowResult, run_turns
from shop_agents.base import MODEL, instructions
from shop_agents.claims import make_claims
from shop_agents.context import UserContext
from shop_agents.faq import make_faq
from shop_agents.orders import make_orders

# Hybryda: zasady triage sprawdza sam (faq jako narzędzie), a orders i claims przejmują rozmowę (handoff).
TRIAGE = """Jesteś agentem triage w sklepie internetowym.
- Pytania o ZASADY i terminy sklepu (zwroty, reklamacje, dostawa, płatności) - także ogólne pytania typu
  "ile trwa zwrot środków" - obsługujesz sam narzędziem check_policy_rules.
- Status zamówień i dostaw: przekaż rozmowę do orders.
- Gdy klient chce coś zgłosić lub wykonać (reklamacja lub zwrot do konkretnego zamówienia, wypłata zwrotu
  pieniędzy): przekaż rozmowę do claims.
Jeśli pytanie dotyczy zasad ORAZ zamówienia lub zgłoszenia, najpierw sprawdź zasady narzędziem,
a potem przekaż rozmowę do właściwego specjalisty.
Jeśli pytanie jest niejasne, dopytaj klienta jednym krótkim pytaniem. Jeśli nie dotyczy sklepu, grzecznie odmów."""

# Specjalista przejmuje rozmowę po triage - ma uwzględnić zasady, które triage już sprawdził.
EXTRA = """Jeśli w rozmowie są już wyniki sprawdzenia zasad (check_policy_rules), uwzględnij je w odpowiedzi
razem z odpowiedzią na swoją część pytania."""

TOOL_TO_AGENT = {"check_policy_rules": "faq"}


async def run(
    turns: list[str],
    ctx: UserContext,
    nest_history: bool = False,  # True = historia przekazana dalej jako streszczenie (RunConfig)
) -> FlowResult:
    triage = Agent(
        name="triage",
        instructions=instructions(TRIAGE),
        handoffs=[
            handoff(make_orders(EXTRA), tool_description_override="Status zamówień i dostaw"),
            handoff(make_claims(EXTRA), tool_description_override="Reklamacje i zwroty pieniędzy"),
        ],
        tools=[make_faq().as_tool("check_policy_rules", "Zasady zamówień i zwrotów")],
        model=MODEL,
    )
    config = RunConfig(nest_handoff_history=nest_history)
    return await run_turns(triage, turns, ctx, run_config=config, tool_to_agent=TOOL_TO_AGENT)
