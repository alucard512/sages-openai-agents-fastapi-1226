#!/usr/bin/env python3

from typing import Literal

from agents import RunContextWrapper, function_tool

from rbac import PermissionDenied
from services.claims import ClaimError
from shop_agents.context import AppContext

Ctx = RunContextWrapper[AppContext]


def _call(ctx: Ctx, name: str, fn, *args, **kwargs):
    """Wspólne wywołanie narzędzia: zapis nazwy (logi) + zamiana błędów domenowych i RBAC na {"error": ...}."""
    ctx.context.calls.append(name)
    try:
        return fn(*args, **kwargs)
    except (ClaimError, PermissionDenied, ValueError) as exc:
        return {"error": str(exc)}


def requires(perm: str):
    """is_enabled dla narzędzia: model widzi je tylko, gdy rola rozmówcy ma uprawnienie (RBAC, poziom 1)."""

    def check(ctx: Ctx, agent) -> bool:
        return ctx.context.actor.can(perm)

    return check


# --- orders ---
@function_tool(is_enabled=requires("orders:read_own"))
def get_user_orders(ctx: Ctx) -> list[dict]:
    """Pobiera listę wszystkich zamówień aktualnego klienta (status, towar, kwota, numer przesyłki)."""
    ctx.context.calls.append("get_user_orders")
    return ctx.context.svc.orders.get_user_orders(ctx.context.actor)


@function_tool(is_enabled=requires("orders:read_own"))
def get_order(ctx: Ctx, order_id: int) -> dict:
    """Pobiera szczegóły i status zamówienia aktualnego klienta.

    Args:
        order_id: Numer zamówienia klienta.
    """
    ctx.context.calls.append("get_order")
    return ctx.context.svc.orders.get_order(order_id, ctx.context.actor)


@function_tool(is_enabled=requires("orders:read_own"))
def get_tracking(ctx: Ctx, tracking_id: str) -> dict:
    """Pobiera informacje o przesyłce (przewoźnik, lokalizacja, termin dostawy).

    Args:
        tracking_id: Numer śledzenia przesyłki w formacie "PL" + 9 cyfr, z zamówienia klienta.
    """
    ctx.context.calls.append("get_tracking")
    return ctx.context.svc.orders.get_tracking(tracking_id, ctx.context.actor)


# --- faq ---
@function_tool
def search_rules(ctx: Ctx, query: str) -> list[dict]:
    """Wyszukuje zasady sklepu (zwroty, reklamacje, dostawa, płatności, anulowanie).

    Args:
        query: Pytanie lub słowa kluczowe, np. "termin zwrotu".
    """
    ctx.context.calls.append("search_rules")
    return ctx.context.svc.faq.search(query)


# --- claims (klient) ---
@function_tool(is_enabled=requires("claims:read_own"))
def get_user_claims(ctx: Ctx) -> list[dict]:
    """Pobiera listę reklamacji i zwrotów aktualnego klienta wraz ze statusami."""
    return _call(ctx, "get_user_claims", ctx.context.svc.claims.list_claims, ctx.context.actor)


@function_tool(is_enabled=requires("claims:read_own"))
def get_claim_status(ctx: Ctx, claim_id: str) -> dict:
    """Pobiera status zgłoszenia klienta i historię jego zdarzeń.

    Args:
        claim_id: Numer zgłoszenia, np. "R-2".
    """
    return _call(ctx, "get_claim_status", ctx.context.svc.claims.get_claim, claim_id, ctx.context.actor)


@function_tool(is_enabled=requires("claims:create_own"))
def create_claim(
    ctx: Ctx, order_id: int, kind: Literal["zwrot", "reklamacja"], reason: str
) -> dict:
    """Rejestruje zgłoszenie (zwrot lub reklamację) do dostarczonego zamówienia klienta.

    Zgłoszenie dostaje status "received" i jest automatycznie rozpatrywane w tle: łatwe zwroty bywają
    akceptowane od razu (wraz ze zwrotem pieniędzy), pozostałe trafiają do pracownika. Zwrot pieniędzy
    wykonuje system - nie obiecuj go, tylko podaj numer zgłoszenia i że status można sprawdzić.

    Args:
        order_id: Numer zamówienia klienta.
        kind: "zwrot" albo "reklamacja".
        reason: Krótki powód zgłoszenia podany przez klienta.
    """
    app = ctx.context
    result = _call(ctx, "create_claim", app.svc.claims.create_claim, app.actor, order_id, kind, reason, app.chat_id)
    if "error" not in result:
        app.new_claims.append(result["claim_id"])  # auto-review ruszy po turze (w tle)
        app.facts.active_claim_id, app.facts.active_order_id = result["claim_id"], order_id
    return result


# --- wspólne: preferencje, fakty, wyszukiwanie rozmów ---
@function_tool
def update_preferences(
    ctx: Ctx,
    lang: Literal["pl", "en"] | None = None,
    tone: Literal["formalny", "swobodny"] | None = None,
    verbosity: Literal["krótko", "szczegółowo"] | None = None,
    notify_channel: Literal["email", "sms", "brak"] | None = None,
) -> dict:
    """Zapisuje preferencje rozmówcy (trwale). Podaj tylko te pola, które rozmówca chce zmienić.

    Args:
        lang: Język odpowiedzi - "pl" albo "en".
        tone: Ton wypowiedzi - "formalny" albo "swobodny".
        verbosity: Długość odpowiedzi - "krótko" albo "szczegółowo".
        notify_channel: Kanał kontaktu o statusach zgłoszeń - "email", "sms" albo "brak".
    """
    app = ctx.context
    result = _call(
        ctx, "update_preferences", app.svc.prefs.update, app.user["user_id"],
        lang=lang, tone=tone, verbosity=verbosity, notify_channel=notify_channel,
    )
    if "error" not in result:
        app.user.update(result)  # od następnego wywołania modelu instrukcje widzą nowe wartości
    return result


@function_tool
def remember_order(ctx: Ctx, order_id: int) -> dict:
    """Zapamiętuje numer zamówienia, o którym toczy się rozmowa.

    Args:
        order_id: Numer zamówienia podany przez rozmówcę.
    """
    ctx.context.calls.append("remember_order")
    ctx.context.facts.active_order_id = order_id
    return ctx.context.facts.to_dict()


@function_tool
def remember_claim(ctx: Ctx, claim_id: str) -> dict:
    """Zapamiętuje numer zgłoszenia (reklamacji lub zwrotu), o którym toczy się rozmowa.

    Args:
        claim_id: Numer zgłoszenia, np. "R-2".
    """
    ctx.context.calls.append("remember_claim")
    ctx.context.facts.active_claim_id = claim_id
    return ctx.context.facts.to_dict()


@function_tool
def remember_issue(ctx: Ctx, issue: str) -> dict:
    """Zapamiętuje problem zgłoszony przez klienta (jedno zdanie).

    Args:
        issue: Krótki opis problemu własnymi słowami klienta.
    """
    ctx.context.calls.append("remember_issue")
    ctx.context.facts.issue = issue
    return ctx.context.facts.to_dict()


@function_tool
def remember_note(ctx: Ctx, note: str) -> dict:
    """Zapamiętuje inny istotny fakt z rozmowy (krótka notatka, np. preferencja dostawy).

    Args:
        note: Jedno krótkie zdanie.
    """
    ctx.context.calls.append("remember_note")
    facts = ctx.context.facts
    if note not in facts.notes:
        facts.notes = [*facts.notes[-4:], note]  # maksymalnie 5 notatek
    return facts.to_dict()


@function_tool(is_enabled=requires("chats:read_own"))
def search_my_chats(ctx: Ctx, query: str, limit: int = 5, offset: int = 0) -> list[dict]:
    """Przeszukuje WCZEŚNIEJSZE rozmowy rozmówcy (poza bieżącą) i zwraca fragmenty z datą i numerem czatu.

    Args:
        query: Słowa kluczowe, np. "paczka klawiatura".
        limit: Ile wyników zwrócić (1-20).
        offset: Ile wyników pominąć (stronicowanie).
    """
    app = ctx.context
    return _call(
        ctx, "search_my_chats", app.svc.chats.search, app.actor, query,
        user_id=app.user["user_id"], exclude_chat_id=app.chat_id, limit=limit, offset=offset,
    )


COMMON_TOOLS = [
    update_preferences, remember_order, remember_claim, remember_issue, remember_note, search_my_chats,
]
