#!/usr/bin/env python3

from dataclasses import dataclass

from agents import RunContextWrapper, function_tool

from services import OrderService


@dataclass
class UserContext:
    """Kontekst wykonania - tożsamość pochodzi z sesji, model go nie widzi ani nie zmienia.

    Przez kontekst wstrzykujemy też zależności narzędzi (narzędzia nie są częścią FastAPI,
    więc nie używają Depends) - dzięki temu w testach można podać fałszywy OrderService.
    """
    email: str
    user_id: int
    orders: OrderService


@function_tool
def get_order(ctx: RunContextWrapper[UserContext], order_id: int) -> dict:
    """Pobiera aktualny status zamówienia aktualnego użytkownika."""
    print(f"[tool] get_order({order_id}) dla user_id={ctx.context.user_id}")
    return ctx.context.orders.get_order(order_id, ctx.context.user_id)


@function_tool
def get_user_orders(ctx: RunContextWrapper[UserContext]) -> list[dict]:
    """Pobiera listę wszystkich zamówień aktualnego użytkownika."""
    print(f"[tool] get_user_orders() dla user_id={ctx.context.user_id}")
    return ctx.context.orders.get_user_orders(ctx.context.user_id)


@function_tool
def get_tracking(ctx: RunContextWrapper[UserContext], tracking_id: str) -> dict:
    """Pobiera informacje o przesyłce z zamówienia aktualnego użytkownika.

    Args:
        tracking_id: Istniejący numer śledzenia przesyłki w formacie "PL" + 9 cyfr.
    """
    print(f"[tool] get_tracking({tracking_id!r}) dla user_id={ctx.context.user_id}")
    return ctx.context.orders.get_tracking(tracking_id, ctx.context.user_id)


TOOLS = [get_order, get_user_orders, get_tracking]
