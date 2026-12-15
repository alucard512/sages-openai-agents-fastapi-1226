#!/usr/bin/env python3

import asyncio
import json  # noqa: F401 - używane po odkomentowaniu logów na końcu
import os

from agents import Agent, Runner
from agents.mcp import MCPServerStreamableHttp
from dotenv import load_dotenv

load_dotenv()

# Demo: agent (Agents SDK) jako KLIENT serwera MCP sklepu. Narzędzia agenta pochodzą z serwera
# (zapytania o zamówienia, reklamacje, ask_assistant...), a tożsamość z tokenu osobistego.
# Token wygenerujesz po zalogowaniu na http://localhost:9000/mcp-tokens.html i ustawisz w .env:
#   SHOP_MCP_TOKEN=shp_...   (opcjonalnie MCP_URL, domyślnie http://localhost:9000/shop-mcp)
# Serwer musi działać (python main.py).
model = os.environ["OPENAI_MODEL"]
url = os.environ.get("MCP_URL", "http://localhost:9000/shop-mcp")
token = os.environ.get("SHOP_MCP_TOKEN")
if not token:
    raise SystemExit("Ustaw SHOP_MCP_TOKEN (token ze strony /mcp-tokens.html) w .env")


async def main() -> None:
    async with MCPServerStreamableHttp(
        params={"url": url, "headers": {"Authorization": f"Bearer {token}"}},
        cache_tools_list=True,
        client_session_timeout_seconds=60,  # ask_assistant uruchamia drugiego agenta po stronie serwera
    ) as shop:
        tools = await shop.list_tools()
        print("Narzędzia serwera dla tej roli:", ", ".join(t.name for t in tools))

        agent = Agent(
            name="Klient MCP",
            instructions="Jesteś pomocnikiem. Korzystaj z narzędzi sklepu i odpowiadaj po polsku, krótko.",
            model=model,
            mcp_servers=[shop],
        )
        result = await Runner.run(agent, "Pokaż moje zamówienia i powiedz, czy któreś kwalifikuje się do zwrotu.")
        print(result.final_output)

    # Odkomentuj, aby zobaczyć logi całej rozmowy (wejście, wywołania narzędzi, odpowiedzi):
    # print("\n--- Elementy rozmowy ---")
    # print(json.dumps(result.to_input_list(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
