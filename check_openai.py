#!/usr/bin/env python3

import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # Load .env

client = OpenAI()
response = client.responses.create(
    model=os.environ["OPENAI_MODEL"],
    instructions="Jesteś asystentem sklepu.",
    input="Jak mogę sprawdzić zamówienie?",
)

print(response.output_text)
