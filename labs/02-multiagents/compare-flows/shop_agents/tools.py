#!/usr/bin/env python3

from typing import Literal

from agents import RunContextWrapper, function_tool

from shop_agents.context import UserContext

Ctx = RunContextWrapper[UserContext]


# --- orders ---
@function_tool
def get_user_orders(ctx: Ctx) -> list[dict]:
    """Pobiera listę wszystkich zamówień aktualnego użytkownika (status, towar, kwota, numer przesyłki)."""
    ctx.context.calls.append("get_user_orders")
    return ctx.context.orders.get_user_orders(ctx.context.user_id)


@function_tool
def get_order(ctx: Ctx, order_id: int) -> dict:
    """Pobiera szczegóły i status zamówienia aktualnego użytkownika."""
    ctx.context.calls.append("get_order")
    return ctx.context.orders.get_order(order_id, ctx.context.user_id)


@function_tool
def get_tracking(ctx: Ctx, tracking_id: str) -> dict:
    """Pobiera informacje o przesyłce (przewoźnik, lokalizacja, termin dostawy).

    Args:
        tracking_id: Numer śledzenia przesyłki w formacie "PL" + 9 cyfr, z zamówienia użytkownika.
    """
    ctx.context.calls.append("get_tracking")
    return ctx.context.orders.get_tracking(tracking_id, ctx.context.user_id)


# --- faq ---
@function_tool
def search_rules(ctx: Ctx, query: str) -> list[dict]:
    """Wyszukuje zasady sklepu (zwroty, reklamacje, dostawa, płatności, anulowanie).

    Args:
        query: Pytanie lub słowa kluczowe, np. "termin zwrotu".
    """
    ctx.context.calls.append("search_rules")
    return ctx.context.faq.search(query)


# --- claims ---
@function_tool
def get_user_claims(ctx: Ctx) -> list[dict]:
    """Pobiera listę reklamacji i zwrotów aktualnego użytkownika."""
    ctx.context.calls.append("get_user_claims")
    return ctx.context.claims.get_user_claims(ctx.context.user_id)


@function_tool
def create_claim(
    ctx: Ctx, order_id: int, kind: Literal["zwrot", "reklamacja"], reason: str
) -> dict:
    """Rejestruje zgłoszenie (zwrot lub reklamację) do dostarczonego zamówienia użytkownika.

    Args:
        order_id: Numer zamówienia użytkownika.
        kind: "zwrot" albo "reklamacja".
        reason: Krótki powód zgłoszenia podany przez użytkownika.
    """
    ctx.context.calls.append("create_claim")
    return ctx.context.claims.create_claim(ctx.context.user_id, order_id, kind, reason)


@function_tool
def refund(ctx: Ctx, claim_id: str) -> dict:
    """Wykonuje zwrot pieniędzy dla przyjętego zgłoszenia typu "zwrot".

    Wolno wywołać DOPIERO po wyraźnej zgodzie użytkownika na zwrot środków.

    Args:
        claim_id: Numer zgłoszenia, np. "R-2".
    """
    ctx.context.calls.append("refund")
    return ctx.context.claims.refund(ctx.context.user_id, claim_id)
