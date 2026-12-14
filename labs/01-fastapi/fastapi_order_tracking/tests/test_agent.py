#!/usr/bin/env python3

from agent import AgentRunner, build_agent
from tools import TOOLS


def test_build_agent_instructions_and_tools():
    agent = build_agent({"name": "Anna Testowa"}, model="test-model")
    assert "Anna Testowa" in agent.instructions
    assert agent.model == "test-model"
    assert agent.tools == TOOLS


def test_agent_runner_passes_injected_dependencies(monkeypatch, orders):
    captured = {}

    class FakeResult:
        final_output = "gotowe"

        def to_input_list(self):
            return ["historia"]

    async def fake_run(agent, history, context, run_config):
        captured.update(agent=agent, history=history, context=context, run_config=run_config)
        return FakeResult()

    monkeypatch.setattr("agent.Runner.run", fake_run)

    import asyncio

    user = {"user_id": 1, "name": "Test", "email": "t@example.com"}
    runner = AgentRunner(model="test-model", orders=orders)
    reply, history = asyncio.run(runner.run(user, [{"role": "user", "content": "hej"}]))

    assert (reply, history) == ("gotowe", ["historia"])
    assert captured["agent"].model == "test-model"
    assert captured["context"].orders is orders
    assert captured["context"].user_id == 1
    # Tag użytkownika trafia do śladu - z niego korzysta centralny procesor (tracing.py).
    assert captured["run_config"].trace_metadata == {"user_id": "1"}
