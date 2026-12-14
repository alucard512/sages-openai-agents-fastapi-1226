#!/usr/bin/env python3

import os

from agents import Agent, Runner

agent = Agent(
    name="Support",
    model=os.environ["OPENAI_MODEL"],
    instructions="""
    Pomagaj klientom sklepu.
    """,
)

result = Runner.run_sync(agent, "Cześć!")

print(result.final_output)
