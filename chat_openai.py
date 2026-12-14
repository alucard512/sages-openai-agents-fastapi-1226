#!/usr/bin/env python3

import json
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI()
model = os.environ["OPENAI_MODEL"]
instructions = "Jesteś asystentem sklepu. Odpowiadaj krótko."

messages = [
    "Jak mogę sprawdzić zamówienie?",
    "A jeśli nie mam konta w sklepie?",
    "Jakie informacje będą mi potrzebne w tym drugim przypadku?",
]

history = []

for message in messages:
    history.append({"role": "user", "content": message})
    response = client.responses.create(
        model=model,
        instructions=instructions,
        input=history,
        store=False,
    )
    print(f"[Response ID]: {response.id}")
    print(f"Użytkownik: {message}")
    print(f"Asystent: {response.output_text}\n")
    history.append({"role": "assistant", "content": response.output_text})

print(json.dumps(history, indent=2))
