#!/usr/bin/env python3

import asyncio

from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken

from shop_mcp.identity import ShopContext


class FakeGateway:
    """Agenci bez modelu: ten sam interfejs co AgentGateway."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    async def stream(self, app, message):
        self.seen.append(message)
        yield {"type": "tool_called", "name": "get_user_orders", "arguments": "{}"}
        yield {"type": "final", "text": f"echo: {message}"}

    async def policy(self, app, question):
        return "Na zwrot masz 14 dni."


def make_shop(svc, scheduled: list | None = None) -> ShopContext:
    async def reviewer(claim, order):
        return {"recommendation": "accept", "reasoning": "test", "flags": []}

    shop = ShopContext(get_svc=lambda: svc, get_reviewer=lambda: reviewer, agents=FakeGateway())
    if scheduled is not None:
        shop.schedule_review = lambda ids: scheduled.extend(ids)  # bez zadań w tle w testach
    return shop


def as_user(server, user_id: int, fn, **client_kwargs):
    """Wykonuje fn(client) w pamięci jako użytkownik: tożsamość jak z nagłówka Authorization (contextvar SDK)."""

    async def go():
        token = auth_context_var.set(
            AuthenticatedUser(AccessToken(token="t", client_id="pat", scopes=["shop"], subject=str(user_id)))
        )
        try:
            async with Client(server, **client_kwargs) as client:
                return await fn(client)
        finally:
            auth_context_var.reset(token)

    return asyncio.run(go())
