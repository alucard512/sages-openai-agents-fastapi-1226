#!/usr/bin/env python3

import argparse
import asyncio
import importlib
import json

from dotenv import load_dotenv

load_dotenv()

from shop_agents.context import make_context  # noqa: E402  (po load_dotenv - czyta OPENAI_MODEL)

FLOWS = ["handoffs", "agent_as_tool", "hybrid", "code_router"]


def parse_options(pairs: list[str]) -> dict:
    """--opt klucz=wartość, np. --opt back_to_triage=true --opt compose=concat"""
    options = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        options[key] = {"true": True, "false": False}.get(value.lower(), value)
    return options


async def main() -> None:
    parser = argparse.ArgumentParser(description="Uruchamia jeden workflow na jednym zapytaniu.")
    parser.add_argument("--flow", choices=FLOWS, default="handoffs")
    parser.add_argument("--query", action="append", required=True, help="kolejne tury (można powtarzać)")
    parser.add_argument("--user", type=int, default=1)
    parser.add_argument("--opt", action="append", default=[], help="opcja workflow: klucz=wartość")
    args = parser.parse_args()

    flow = importlib.import_module(f"flows.{args.flow}")
    ctx = make_context(args.user)
    result = await flow.run(args.query, ctx, **parse_options(args.opt))

    print(f"Odpowiedź: {result.final_output}\n")
    print(f"Ścieżka:   {' -> '.join(result.path)}")
    print(f"Narzędzia: {result.tool_calls}")
    print(f"Tokeny:    in={result.usage.input_tokens} out={result.usage.output_tokens} "
          f"żądań={result.usage.requests}")
    print(f"Czas:      {result.elapsed_s:.2f}s")

    # Odkomentuj, aby zobaczyć logi całej rozmowy (wejście, wywołania narzędzi, odpowiedzi):
    # print("\n--- Elementy rozmowy ---")
    # print(json.dumps(result.history, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    asyncio.run(main())
