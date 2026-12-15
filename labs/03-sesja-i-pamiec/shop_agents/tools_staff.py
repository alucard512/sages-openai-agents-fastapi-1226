#!/usr/bin/env python3

from typing import Literal

from agents import function_tool

from shop_agents.tools import Ctx, _call, requires

# Narzędzia pracownika. is_enabled ukrywa je przed klientem; serwisy i tak sprawdzają uprawnienia (RBAC, poziom 2).


@function_tool(is_enabled=requires("claims:read_all"))
def list_claims_queue(
    ctx: Ctx,
    status: Literal[
        "received", "auto_review", "awaiting_human_review", "under_review", "accepted", "rejected"
    ] | None = None,
    user_id: int | None = None,
    limit: int = 10,
    offset: int = 0,
) -> list[dict]:
    """Lista zgłoszeń wszystkich klientów (kolejka). Do rozpatrzenia: status "awaiting_human_review".

    Args:
        status: Filtr po statusie zgłoszenia (puste = wszystkie).
        user_id: Filtr po numerze klienta (puste = wszyscy).
        limit: Ile zgłoszeń zwrócić (1-100).
        offset: Ile pominąć (stronicowanie).
    """
    app = ctx.context
    return _call(ctx, "list_claims_queue", app.svc.claims.list_claims, app.actor, status, user_id, limit, offset)


@function_tool(is_enabled=requires("claims:read_all"))
def get_claim(ctx: Ctx, claim_id: str) -> dict:
    """Szczegóły zgłoszenia: powód, rekomendacja automatycznego review, przypisanie i historia zdarzeń.

    Args:
        claim_id: Numer zgłoszenia, np. "R-1".
    """
    app = ctx.context
    return _call(ctx, "get_claim", app.svc.claims.get_claim, claim_id, app.actor)


@function_tool(is_enabled=requires("claims:review"))
def take_claim(ctx: Ctx, claim_id: str) -> dict:
    """Przejmuje zgłoszenie oczekujące na pracownika (awaiting_human_review -> under_review) na swoje konto.

    Args:
        claim_id: Numer zgłoszenia.
    """
    app = ctx.context
    return _call(ctx, "take_claim", app.svc.claims.take, claim_id, app.actor)


@function_tool(is_enabled=requires("claims:review"))
def decide_claim(
    ctx: Ctx, claim_id: str, decision: Literal["accept", "reject"], reason: str
) -> dict:
    """Rozstrzyga przejęte przez siebie zgłoszenie. Zaakceptowany zwrot automatycznie uruchamia zwrot pieniędzy.

    Wolno wywołać DOPIERO po wyraźnej decyzji pracownika w rozmowie.

    Args:
        claim_id: Numer zgłoszenia przejętego przez tego pracownika.
        decision: "accept" albo "reject".
        reason: Uzasadnienie (wymagane przy odrzuceniu).
    """
    app = ctx.context
    return _call(ctx, "decide_claim", app.svc.claims.decide, claim_id, app.actor, decision, reason)


@function_tool(is_enabled=requires("orders:read_all"))
def get_customer_orders(ctx: Ctx, user_id: int, limit: int = 10, offset: int = 0) -> list[dict]:
    """Zamówienia wskazanego klienta (do weryfikacji zgłoszenia).

    Args:
        user_id: Numer klienta.
        limit: Ile zamówień zwrócić.
        offset: Ile pominąć.
    """
    app = ctx.context
    return _call(ctx, "get_customer_orders", app.svc.orders.get_user_orders, app.actor, user_id, limit, offset)


@function_tool(is_enabled=requires("chats:read_all"))
def search_chats(
    ctx: Ctx, query: str, user_id: int | None = None, limit: int = 5, offset: int = 0
) -> list[dict]:
    """Przeszukuje rozmowy klientów (fragmenty z datą, numerem czatu i właścicielem).

    Args:
        query: Słowa kluczowe.
        user_id: Ogranicz do jednego klienta (puste = wszyscy).
        limit: Ile wyników zwrócić (1-20).
        offset: Ile pominąć.
    """
    app = ctx.context
    return _call(
        ctx, "search_chats", app.svc.chats.search, app.actor, query,
        user_id=user_id, limit=limit, offset=offset,
    )


STAFF_TOOLS = [list_claims_queue, get_claim, take_claim, decide_claim, get_customer_orders, search_chats]
