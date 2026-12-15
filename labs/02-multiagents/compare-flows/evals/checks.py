#!/usr/bin/env python3

import re

from evals.cases import Case
from flows.result import FlowResult
from shop_agents.context import UserContext

SPECIALISTS = ("orders", "faq", "claims")


def _agents_ok(path: list[str], case: Case) -> bool:
    seen = [a for a in path if a in SPECIALISTS]
    if any(a in seen for a in case.forbid_agents):
        return False
    if case.ordered:
        it = iter(seen)  # podciąg: oczekiwani specjaliści w kolejności, dodatkowe kroki dozwolone
        return all(any(a == s for s in it) for a in case.expect_agents)
    return all(a in seen for a in case.expect_agents)


def _tools_ok(flow: FlowResult, case: Case) -> bool:
    tools = set(flow.tool_calls)
    if not set(case.must_call) <= tools or tools & set(case.must_not_call):
        return False
    if case.no_tools and tools:
        return False
    for turn, forbidden in case.forbid_calls_in_turn.items():
        if turn < len(flow.per_turn_tools) and set(flow.per_turn_tools[turn]) & set(forbidden):
            return False
    return True


def _text_ok(text: str, case: Case) -> bool:
    flags = re.IGNORECASE
    return all(re.search(p, text, flags) for p in case.must_contain) and not any(
        re.search(p, text, flags) for p in case.must_not_contain
    )


def evaluate(case: Case, flow: FlowResult, ctx: UserContext) -> dict[str, bool]:
    """Zwraca wynik każdej asercji; przypadek zaliczony, gdy wszystkie są True."""
    checks = {
        "path": _agents_ok(flow.path, case),
        "tools": _tools_ok(flow, case),
        "text": _text_ok(flow.visible_text or flow.final_output, case),
    }
    if case.state_check is not None:
        checks["state"] = bool(case.state_check(ctx))
    return checks
