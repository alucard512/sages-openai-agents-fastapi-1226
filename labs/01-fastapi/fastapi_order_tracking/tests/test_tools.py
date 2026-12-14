#!/usr/bin/env python3

import asyncio
import json

from agents.tool_context import ToolContext

from tools import UserContext, get_order, get_tracking, get_user_orders


class FakeOrders:
    """Fałszywy OrderService - dowodzi, że narzędzia korzystają z ctx.context.orders."""

    def get_order(self, order_id, user_id):
        return {"fake": "order", "order_id": order_id, "user_id": user_id}

    def get_user_orders(self, user_id):
        return [{"fake": "orders", "user_id": user_id}]

    def get_tracking(self, tracking_id, user_id):
        return {"fake": "tracking", "tracking_id": tracking_id, "user_id": user_id}


def invoke(tool, args: dict) -> object:
    ctx = ToolContext(
        context=UserContext(email="a@example.com", user_id=7, orders=FakeOrders()),
        tool_name=tool.name,
        tool_call_id="call_1",
        tool_arguments=json.dumps(args),
    )
    result = asyncio.run(tool.on_invoke_tool(ctx, json.dumps(args)))
    # SDK zwraca wynik jako JSON (str) albo gotowy obiekt - normalizujemy do obiektu.
    return json.loads(result) if isinstance(result, str) else result


def test_get_order_uses_injected_service_and_context_user():
    result = invoke(get_order, {"order_id": 5})
    assert result == {"fake": "order", "order_id": 5, "user_id": 7}


def test_get_user_orders_uses_injected_service():
    result = invoke(get_user_orders, {})
    assert result == [{"fake": "orders", "user_id": 7}]


def test_get_tracking_uses_injected_service():
    result = invoke(get_tracking, {"tracking_id": "PL123456789"})
    assert result == {"fake": "tracking", "tracking_id": "PL123456789", "user_id": 7}


def test_tools_do_not_expose_context_to_model():
    for tool in (get_order, get_user_orders, get_tracking):
        assert "ctx" not in tool.params_json_schema.get("properties", {})
