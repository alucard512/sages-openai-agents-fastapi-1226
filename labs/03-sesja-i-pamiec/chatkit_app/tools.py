#!/usr/bin/env python3

from typing import Literal

from agents import function_tool

from chatkit_app import widgets
from shop_agents.agents import Extras, ExtrasMap
from shop_agents.tools import Ctx, _call, requires

# Narzędzia-widgety: zamiast zwracać JSON do opisania przez model, strumieniują interaktywny widget do czatu.
# Widget i tak powstaje z tych samych serwisów (z RBAC), a modelowi wracają tylko jedno zdanie potwierdzenia.


async def _show(ctx: Ctx, name: str, widget, copy_text: str) -> str:
    ctx.context.calls.append(name)
    await ctx.context.ck.stream_widget(widget, copy_text=copy_text)
    return "Widget pokazany w czacie. Dodaj najwyżej jedno zdanie komentarza i nie przepisuj jego treści."


@function_tool(is_enabled=requires("orders:read_own"))
async def show_orders(ctx: Ctx) -> str:
    """Pokazuje klientowi interaktywną listę jego zamówień (widget z przyciskami)."""
    app = ctx.context
    orders = app.svc.orders.get_user_orders(app.actor)
    summary = "; ".join(f"#{o['order_id']} {o['item']} ({o['status']})" for o in orders) or "brak zamówień"
    return await _show(ctx, "show_orders", widgets.orders_list(orders), f"Lista zamówień klienta: {summary}")


@function_tool(is_enabled=requires("claims:create_own"))
async def show_claim_form(ctx: Ctx, order_id: int | None = None) -> str:
    """Pokazuje formularz zgłoszenia zwrotu lub reklamacji (wybór zamówienia, rodzaju i powodu).

    Użyj, gdy klient chce coś zgłosić, a nie podał numeru zamówienia lub powodu.

    Args:
        order_id: Numer zamówienia do wstępnego zaznaczenia (opcjonalnie).
    """
    app = ctx.context
    delivered = [o for o in app.svc.orders.get_user_orders(app.actor) if o["status"] == "dostarczone"]
    return await _show(
        ctx, "show_claim_form", widgets.claim_form(delivered, order_id), "Formularz nowego zgłoszenia (zwrot lub reklamacja)"
    )


@function_tool(is_enabled=requires("claims:read_own"))
async def show_my_claims(ctx: Ctx) -> str:
    """Pokazuje klientowi listę jego zgłoszeń (zwroty i reklamacje) z aktualnymi statusami."""
    app = ctx.context
    claims = app.svc.claims.list_claims(app.actor)
    summary = "; ".join(f"{c['claim_id']} {c['status_label']}" for c in claims) or "brak zgłoszeń"
    return await _show(ctx, "show_my_claims", widgets.claims_list(claims, "Twoje zgłoszenia"), f"Zgłoszenia klienta: {summary}")


@function_tool
async def show_preferences_form(ctx: Ctx) -> str:
    """Pokazuje formularz preferencji (język, ton, długość odpowiedzi, kanał powiadomień).

    Użyj, gdy rozmówca chce zmienić ustawienia, ale nie powiedział, które i na jakie wartości.
    """
    app = ctx.context
    prefs = app.svc.prefs.get(app.user["user_id"])
    return await _show(ctx, "show_preferences_form", widgets.prefs_form(prefs), "Formularz preferencji")


# --- pracownik ---
@function_tool(is_enabled=requires("claims:read_all"))
async def show_claims_queue(
    ctx: Ctx,
    status: Literal["received", "auto_review", "awaiting_human_review", "under_review", "accepted", "rejected"]
    | None = "awaiting_human_review",
    user_id: int | None = None,
) -> str:
    """Pokazuje kolejkę zgłoszeń (domyślnie oczekujące na pracownika) jako klikalną listę.

    Args:
        status: Filtr po statusie (puste = wszystkie).
        user_id: Filtr po numerze klienta (puste = wszyscy).
    """
    app = ctx.context
    claims = app.svc.claims.list_claims(app.actor, status, user_id)
    summary = "; ".join(f"{c['claim_id']} {c['status_label']}" for c in claims) or "pusto"
    return await _show(ctx, "show_claims_queue", widgets.claims_list(claims, "Kolejka zgłoszeń"), f"Kolejka zgłoszeń: {summary}")


@function_tool(is_enabled=requires("claims:read_all"))
async def show_claim_card(ctx: Ctx, claim_id: str) -> dict | str:
    """Pokazuje kartę zgłoszenia z historią i przyciskami: przejęcie, a po przejęciu formularz decyzji.

    Args:
        claim_id: Numer zgłoszenia, np. "R-1".
    """
    app = ctx.context
    result = _call(ctx, "show_claim_card", app.svc.claims.get_claim, claim_id, app.actor)
    if "error" in result:
        return result
    card = widgets.claim_card(result, result["events"], me=app.actor.user_id, staff=True)
    return await _show(ctx, "show_claim_card", card, f"Karta zgłoszenia {claim_id} ({result['status_label']})")


CLIENT_EXTRAS: ExtrasMap = {
    "triage": Extras([show_preferences_form], "Gdy rozmówca chce zmienić ustawienia, ale nie podał które, pokaż show_preferences_form."),
    "orders": Extras(
        [show_orders],
        "Gdy klient prosi o listę lub przegląd zamówień, wywołaj show_orders (interaktywny widget) zamiast wypisywać listę "
        "tekstem. Szczegóły jednego zamówienia podaj tekstem.",
    ),
    "claims": Extras(
        [show_claim_form, show_my_claims],
        "Gdy klient chce coś zgłosić, a nie podał numeru zamówienia lub powodu, wywołaj show_claim_form zamiast dopytywać "
        "tekstem. Gdy pyta o swoje zgłoszenia, wywołaj show_my_claims.",
    ),
}
STAFF_EXTRAS: ExtrasMap = {
    "staff": Extras(
        [show_claims_queue, show_claim_card, show_preferences_form],
        "Kolejkę pokazuj widgetem show_claims_queue, a szczegóły zgłoszenia widgetem show_claim_card - pracownik może tam "
        "przejąć zgłoszenie i podjąć decyzję przyciskami. Narzędzi take_claim i decide_claim używaj tylko, gdy pracownik "
        "wyraźnie poprosi o to w rozmowie.",
    ),
}
