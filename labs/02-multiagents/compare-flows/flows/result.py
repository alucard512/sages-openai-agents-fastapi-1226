#!/usr/bin/env python3

import time
from dataclasses import dataclass, field

from agents import HandoffOutputItem, ItemHelpers, MessageOutputItem, ToolCallItem, Usage


@dataclass
class FlowResult:
    """Wspólny wynik każdego workflow - dzięki temu runner evali może je wymieniać."""

    final_output: str = ""  # odpowiedź z ostatniej tury
    path: list[str] = field(default_factory=list)  # kolejność agentów, np. ["triage", "orders"]
    tool_calls: list[str] = field(default_factory=list)  # nazwy narzędzi (także agent-as-tool)
    usage: Usage = field(default_factory=Usage)  # tokeny + liczba żądań (suma po turach)
    elapsed_s: float = 0.0  # czas ścienny (suma po turach)
    per_turn_tools: list[list[str]] = field(default_factory=list)  # narzędzia per tura (asercje refund)
    history: list = field(default_factory=list)  # pełna historia rozmowy (do logów)
    # Wszystkie wiadomości asystenta z ostatniej tury (w handoffach użytkownik widzi także
    # wiadomości wcześniejszych agentów, a final_output to tylko ostatnia z nich).
    visible_text: str = ""

    def add_path(self, name: str) -> None:
        if not self.path or self.path[-1] != name:
            self.path.append(name)


def collect(
    result,
    flow: FlowResult,
    first_agent: str,
    ctx,
    calls_before: int,
    tool_to_agent: dict[str, str] | None = None,
) -> None:
    """Dopisuje do FlowResult ścieżkę, narzędzia i zużycie z jednego RunResult.

    tool_to_agent - mapa nazw narzędzi "agent jako narzędzie" na nazwę agenta (do ścieżki).
    Narzędzia-liście (get_order, refund...) bierzemy z ctx.calls, bo wywołania wewnątrz
    agenta-narzędzia nie są widoczne w new_items zewnętrznego runu.
    """
    tool_to_agent = tool_to_agent or {}
    flow.add_path(first_agent)
    outer_tools: list[str] = []
    messages: list[str] = []
    for item in result.new_items:
        if isinstance(item, MessageOutputItem):
            messages.append(ItemHelpers.text_message_output(item))
        if isinstance(item, HandoffOutputItem):
            flow.add_path(item.source_agent.name)
            flow.add_path(item.target_agent.name)
        elif isinstance(item, ToolCallItem):
            name = getattr(item.raw_item, "name", None)
            if name in tool_to_agent:
                outer_tools.append(name)
                flow.path.append(tool_to_agent[name])
    turn_tools = outer_tools + ctx.calls[calls_before:]
    flow.visible_text = "\n".join(m for m in messages if m)
    flow.tool_calls.extend(turn_tools)
    flow.per_turn_tools.append(turn_tools)
    add_usage(flow.usage, result.context_wrapper.usage)


def add_usage(total: Usage, other: Usage) -> None:
    total.requests += other.requests
    total.input_tokens += other.input_tokens
    total.output_tokens += other.output_tokens
    total.total_tokens += other.total_tokens


class Timer:
    def __enter__(self):
        self.start = time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.elapsed = time.perf_counter() - self.start


async def run_turns(
    start_agent,
    turns: list[str],
    ctx,
    run_config=None,
    tool_to_agent: dict[str, str] | None = None,
) -> FlowResult:
    """Wspólna pętla tur dla workflow opartych o jednego agenta startowego (handoffs, as_tool).

    Historia przechodzi przez result.to_input_list(), a kolejna tura startuje od ostatniego agenta
    (w workflow z handoffami to agent, który skończył poprzednią turę).
    """
    from agents import Runner  # import lokalny - result.py nie musi znać Runnera przy samym typie

    flow = FlowResult()
    agent, history, result = start_agent, None, None
    with Timer() as timer:
        for turn in turns:
            user_input = turn if history is None else history + [{"role": "user", "content": turn}]
            before = len(ctx.calls)
            result = await Runner.run(agent, user_input, context=ctx, run_config=run_config)
            collect(result, flow, agent.name, ctx, before, tool_to_agent)
            history, agent = result.to_input_list(), result.last_agent
    flow.elapsed_s = timer.elapsed
    flow.final_output = str(result.final_output)
    flow.history = history
    return flow
