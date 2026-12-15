#!/usr/bin/env python3

from collections.abc import AsyncIterator
from typing import Protocol

from agents import RunConfig, Runner, SessionSettings
from openai.types.responses import ResponseTextDeltaEvent

from shop_agents.agents import make_staff, make_triage
from shop_agents.context import AppContext
from shop_agents.turn import session_for

SESSION_LIMIT = 20  # ile ostatnich elementów sesji trafia do modelu (D20); resztę zastępują fakty


def keep_complete_turns(history: list, new_input: list) -> list:
    """Po obcięciu limitem historia może zaczynać się w środku tury (np. od wyniku narzędzia) - przycinamy ją
    do pierwszej wiadomości użytkownika (wzorzec z dokumentacji SDK), by nie wysłać wyniku bez wywołania."""
    for index, item in enumerate(history):
        if item.get("role") == "user":
            return history[index:] + new_input
    return new_input  # brak pełnej tury w oknie - lepiej zgubić stary kontekst niż zepsuć żądanie


RUN_CONFIG = RunConfig(
    session_settings=SessionSettings(limit=SESSION_LIMIT),
    session_input_callback=keep_complete_turns,
    workflow_name="Shop memory",
)


class ChatAgent(Protocol):
    """Interfejs, od którego zależy API - w testach wystarczy podstawić fałszywą implementację."""

    async def run(self, ctx: AppContext, message: str) -> str: ...

    def stream(self, ctx: AppContext, message: str) -> AsyncIterator[dict]: ...


def entry_agent(ctx: AppContext):
    """Klient zaczyna zawsze od triage (D4), pracownik rozmawia z agentem staff (D22)."""
    return make_staff() if ctx.actor.role == "employee" else make_triage()


def _attr(obj, name):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


class AgentRunner:
    """Prawdziwy agent (OpenAI Agents SDK) z trwałą sesją SQLite per (user, czat)."""

    async def run_raw(self, ctx: AppContext, message: str):
        return await Runner.run(
            entry_agent(ctx),
            message,
            context=ctx,
            session=session_for(ctx.svc, ctx.user["user_id"], ctx.chat_id),
            run_config=RUN_CONFIG,
            max_turns=12,
        )

    async def run(self, ctx: AppContext, message: str) -> str:
        result = await self.run_raw(ctx, message)
        return str(result.final_output)

    async def stream(self, ctx: AppContext, message: str) -> AsyncIterator[dict]:
        """Zdarzenia dla SSE: delta | tool_called | tool_output | handoff, na końcu final z pełnym tekstem."""
        result = Runner.run_streamed(
            entry_agent(ctx),
            message,
            context=ctx,
            session=session_for(ctx.svc, ctx.user["user_id"], ctx.chat_id),
            run_config=RUN_CONFIG,
            max_turns=12,
        )
        async for event in result.stream_events():
            if event.type == "raw_response_event" and isinstance(event.data, ResponseTextDeltaEvent):
                yield {"type": "delta", "text": event.data.delta}
            elif event.type == "run_item_stream_event":
                item = event.item
                if event.name == "tool_called":
                    yield {
                        "type": "tool_called",
                        "name": _attr(item.raw_item, "name"),
                        "arguments": _attr(item.raw_item, "arguments"),
                    }
                elif event.name == "tool_output":
                    yield {"type": "tool_output", "output": str(item.output)}
                elif event.name == "handoff_occured":
                    yield {
                        "type": "handoff",
                        "from": getattr(item.source_agent, "name", None),
                        "to": getattr(item.target_agent, "name", None),
                    }
        yield {"type": "final", "text": str(result.final_output)}
