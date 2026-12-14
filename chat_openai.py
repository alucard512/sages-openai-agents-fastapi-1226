#!/usr/bin/env python3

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

previous_response_id = None

for message in messages:
    response = client.responses.create(
        model=model,
        instructions=instructions,
        input=message,
        previous_response_id=previous_response_id,
    )
    print(f"[Response ID]: {response.id}")
    print(f"Użytkownik: {message}")
    print(f"Asystent: {response.output_text}\n")
    previous_response_id = response.id
