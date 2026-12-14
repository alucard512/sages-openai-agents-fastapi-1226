#!/usr/bin/env python3

import os

from openai import OpenAI

client = OpenAI()
response = client.responses.create(
    model=os.environ["OPENAI_MODEL"],
    instructions="Jesteś asystentem sklepu.",
    input="Jak mogę sprawdzić zamówienie?",
)

print(response.output_text)
