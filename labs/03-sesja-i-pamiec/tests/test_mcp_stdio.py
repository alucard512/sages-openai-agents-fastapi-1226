#!/usr/bin/env python3

import asyncio
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from shop_mcp.server import build_mcp_server
from shop_mcp.tokens import PAT, TokenService
from tests.mcp_helpers import make_shop

LAB_DIR = Path(__file__).resolve().parent.parent


def test_stdio_tozsamosc_z_tokenu_sprawdzana_przy_kazdym_wywolaniu(svc):
    tokens = TokenService(svc.db)
    token, info = tokens.create(1, PAT)
    shop = make_shop(svc)
    shop.stdio_token = token
    server = build_mcp_server(shop, http=False)

    async def go():
        async with Client(server) as client:  # bez nagłówka Authorization: tożsamość tylko z tokenu stdio
            tools = {t.name for t in (await client.list_tools()).tools}
            first = await client.call_tool("get_user_orders", {})
            tokens.revoke(1, info["id"])  # unieważnienie w trakcie życia procesu
            second = await client.call_tool("get_user_orders", {})
            return tools, first, second

    tools, first, second = asyncio.run(go())
    assert "create_claim" in tools and "decide_claim" not in tools  # token klienta = widok klienta
    assert not first.is_error and {o["order_id"] for o in first.structured_content["result"]} >= {1001, 1002}
    assert second.is_error and "wygasł" in second.content[0].text


def test_stdio_proces_potomny_jak_uruchamia_go_claude_code(svc):
    token, _ = TokenService(svc.db).create(101, PAT)  # pracownik
    env = {**os.environ, "DB_PATH": svc.db.path, "SHOP_MCP_TOKEN": token, "OPENAI_MODEL": "test-model"}
    params = StdioServerParameters(command=sys.executable, args=[str(LAB_DIR / "mcp_stdio.py")], env=env)

    async def go():
        async with asyncio.timeout(60):
            async with Client(params) as client:
                return {t.name for t in (await client.list_tools()).tools}

    tools = asyncio.run(go())
    assert {"list_claims_queue", "decide_claim"} <= tools and "create_claim" not in tools
