#!/usr/bin/env python3

import asyncio
from typing import Literal

from agents import Agent, Runner
from pydantic import BaseModel

from flows.result import FlowResult, Timer, add_usage
from shop_agents.base import MODEL, instructions
from shop_agents.claims import make_claims
from shop_agents.context import UserContext
from shop_agents.faq import make_faq
from shop_agents.orders import make_orders


class Task(BaseModel):
    agent: Literal["orders", "faq", "claims"]
    question: str  # samodzielne pytanie dla specjalisty (numery zamówień, powód, potwierdzenie klienta)


class RoutingDecision(BaseModel):
    tasks: list[Task]  # puste, gdy trzeba dopytać lub pytanie jest poza zakresem
    reply: str | None  # odpowiedź dla klienta, gdy tasks jest puste (dopytanie lub odmowa)


ROUTER = """Jesteś routerem w sklepie internetowym. Nie odpowiadasz merytorycznie - tylko planujesz pracę specjalistów:
- orders - status zamówień i dostaw,
- faq - zasady i terminy sklepu (zwroty, reklamacje, dostawa, płatności) - także ogólne pytania typu "ile trwa zwrot środków",
- claims - TYLKO gdy klient chce coś zgłosić lub wykonać: złożyć reklamację lub zwrot do konkretnego zamówienia
  albo wypłacić zwrot pieniędzy.
Dla KAŻDEGO tematu z wiadomości klienta dodaj osobne zadanie (agent + pytanie). Pytanie ma być samodzielne,
bo specjalista nie widzi rozmowy: podaj numery zamówień i zgłoszeń, powód podany przez klienta (dosłownie)
oraz wyraźne potwierdzenie klienta, jeśli je wyraził (np. zgodę na zwrot pieniędzy dla zgłoszenia R-2).
Gdy klient odpowiada na pytanie z poprzedniej wiadomości (np. potwierdza), uwzględnij to wprost w pytaniu
i odwołaj się do kontekstu rozmowy (numer zamówienia, numer zgłoszenia).
Jeśli pytanie jest niejasne, zostaw tasks puste i w reply zadaj jedno krótkie pytanie doprecyzowujące.
Jeśli pytanie nie dotyczy sklepu, zostaw tasks puste i w reply grzecznie odmów."""

COMPOSER = """Łączysz odpowiedzi specjalistów sklepu w jedną spójną odpowiedź dla klienta, po polsku, krótko.
Nie dodawaj żadnych faktów spoza odpowiedzi specjalistów i nie pomijaj liczb, terminów ani numerów."""


async def _run_specialist(agent: Agent, question: str, ctx: UserContext, flow: FlowResult) -> str:
    result = await Runner.run(agent, question, context=ctx)
    add_usage(flow.usage, result.context_wrapper.usage)
    return str(result.final_output)


async def run(
    turns: list[str],
    ctx: UserContext,
    parallel: bool = False,  # True = specjaliści równolegle (asyncio.gather), False = po kolei
    compose: Literal["llm", "concat"] = "llm",  # jak złożyć odpowiedź z wielu specjalistów
) -> FlowResult:
    router = Agent(name="router", instructions=instructions(ROUTER), output_type=RoutingDecision, model=MODEL)
    composer = Agent(name="composer", instructions=COMPOSER, model=MODEL)

    flow = FlowResult()
    chat: list[dict] = []  # historia dla routera: wiadomości klienta i odpowiedzi końcowe
    with Timer() as timer:
        for turn in turns:
            before = len(ctx.calls)
            chat.append({"role": "user", "content": turn})
            routed = await Runner.run(router, chat, context=ctx)
            add_usage(flow.usage, routed.context_wrapper.usage)
            decision: RoutingDecision = routed.final_output
            flow.add_path("router")

            if not decision.tasks:
                answer = decision.reply or ""
            else:
                for task in decision.tasks:
                    flow.add_path(task.agent)
                makers = {"orders": make_orders, "faq": make_faq, "claims": make_claims}
                specialists = [(makers[t.agent](), t.question) for t in decision.tasks]

                if parallel:
                    answers = await asyncio.gather(
                        *[_run_specialist(a, q, ctx, flow) for a, q in specialists]
                    )
                else:
                    answers = []
                    for agent, question in specialists:
                        # Sekwencja: kolejny specjalista widzi ustalenia poprzednich.
                        if answers:
                            question += "\n\nUstalenia poprzednich specjalistów:\n" + "\n".join(answers)
                        answers.append(await _run_specialist(agent, question, ctx, flow))

                if len(answers) == 1:
                    answer = answers[0]  # jedna odpowiedź - composer niepotrzebny
                elif compose == "llm":
                    flow.add_path("composer")
                    composed = await Runner.run(
                        composer,
                        "Pytanie klienta: " + turn + "\n\nOdpowiedzi specjalistów:\n" + "\n---\n".join(answers),
                        context=ctx,
                    )
                    add_usage(flow.usage, composed.context_wrapper.usage)
                    answer = str(composed.final_output)
                else:
                    answer = "\n\n".join(answers)

            chat.append({"role": "assistant", "content": answer})
            turn_tools = ctx.calls[before:]
            flow.tool_calls.extend(turn_tools)
            flow.per_turn_tools.append(turn_tools)
            flow.final_output = flow.visible_text = answer
    flow.elapsed_s = timer.elapsed
    flow.history = chat
    return flow
