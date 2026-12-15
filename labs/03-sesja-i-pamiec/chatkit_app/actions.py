#!/usr/bin/env python3

from collections.abc import AsyncIterator
from datetime import datetime

from chatkit.server import stream_widget
from chatkit.types import (
    HiddenContextItem, ThreadItemDoneEvent, ThreadItemReplacedEvent, ThreadMetadata, ThreadStreamEvent, WidgetItem,
)

from chatkit_app import widgets
from chatkit_app.context import CkRequestContext
from rbac import PermissionDenied
from services.claims import ClaimError

# Obsługa akcji widgetów: przyciski i formularze wołają serwisy BEZ udziału modelu.
# Payload pochodzi od klienta - nigdy nie zawiera user_id, a serwis każdorazowo sprawdza uprawnienia i własność.


def value(payload: dict, key: str, default=None):
    """Wartość pola formularza: ChatKit dokleja je do payloadu kluczem = name (obsługujemy też zagnieżdżenie)."""
    if key in payload:
        return payload[key]
    nested = payload.get("form")
    if isinstance(nested, dict) and key in nested:
        return nested[key]
    return default


async def show(server, thread: ThreadMetadata, widget, copy_text: str, sender: WidgetItem | None = None, replace=False):
    """Zastępuje widget-nadawcę (replace=True) albo dodaje nowy element do wątku."""
    if replace and sender is not None:
        yield ThreadItemReplacedEvent(item=sender.model_copy(update={"widget": widget, "copy_text": copy_text}))
    else:
        async for event in stream_widget(thread, widget, copy_text, lambda t: server.store.generate_item_id(t, thread, None)):
            yield event


def hidden_note(server, thread: ThreadMetadata, context: CkRequestContext, text: str) -> ThreadItemDoneEvent:
    """Ukryty kontekst: model zobaczy zdarzenie przy następnej wiadomości, klient nie."""
    return ThreadItemDoneEvent(item=HiddenContextItem(
        id=server.store.generate_item_id("sdk_hidden_context", thread, context),
        thread_id=thread.id, created_at=datetime.now(), content=text,
    ))


def remember_facts(thread: ThreadMetadata, **changes) -> None:
    facts = dict(thread.metadata.get("facts", {}))
    facts.update({k: v for k, v in changes.items() if v is not None})
    thread.metadata = {**thread.metadata, "facts": facts}


# --- klient ---
async def order_open(server, thread, payload, sender, context: CkRequestContext) -> AsyncIterator[ThreadStreamEvent]:
    svc, actor = context.svc, context.actor
    order = svc.orders.get_order(int(payload.get("order_id", 0)), actor)
    if "error" in order:
        async for e in show(server, thread, widgets.error_card(order["error"]), order["error"]):
            yield e
        return
    tracking = svc.orders.get_tracking(order["tracking_id"], actor) if order.get("tracking_id") else None
    if tracking and "error" in tracking:
        tracking = None
    can_claim = order["status"] == "dostarczone" and actor.can("claims:create_own")
    remember_facts(thread, active_order_id=order["order_id"])
    async for e in show(server, thread, widgets.order_card(order, tracking, can_claim), f"Karta zamówienia #{order['order_id']}"):
        yield e


async def claim_start(server, thread, payload, sender, context: CkRequestContext) -> AsyncIterator[ThreadStreamEvent]:
    svc, actor = context.svc, context.actor
    actor.require("claims:create_own")
    delivered = [o for o in svc.orders.get_user_orders(actor) if o["status"] == "dostarczone"]
    selected = payload.get("order_id")
    async for e in show(server, thread, widgets.claim_form(delivered, int(selected) if selected else None), "Formularz nowego zgłoszenia"):
        yield e


async def claim_create(server, thread, payload, sender, context: CkRequestContext) -> AsyncIterator[ThreadStreamEvent]:
    svc, actor = context.svc, context.actor
    try:
        order_id = int(value(payload, "order_id", 0) or 0)
        claim = svc.claims.create_claim(
            actor, order_id, value(payload, "kind", ""), (value(payload, "reason", "") or "").strip() or "brak opisu", thread.id
        )
    except (ClaimError, ValueError) as exc:
        text = str(exc) if isinstance(exc, ClaimError) else "Wybierz zamówienie i rodzaj zgłoszenia."
        async for e in show(server, thread, widgets.error_card(text), text):
            yield e
        return
    server.schedule_review(context, [claim["claim_id"]])
    remember_facts(thread, active_claim_id=claim["claim_id"], active_order_id=order_id, issue=claim["reason"])
    yield hidden_note(server, thread, context, f"Klient złożył formularzem zgłoszenie {claim['claim_id']} "
                      f"({claim['kind']}, zamówienie {order_id}, powód: {claim['reason']}).")
    events = svc.claims.get_claim(claim["claim_id"], actor)["events"]
    async for e in show(server, thread, widgets.claim_card(claim, events), f"Zgłoszenie {claim['claim_id']} przyjęte", sender, replace=True):
        yield e


async def prefs_save(server, thread, payload, sender, context: CkRequestContext) -> AsyncIterator[ThreadStreamEvent]:
    from services.prefs import PREF_CHOICES

    context.actor.require("prefs:write_own")
    try:
        prefs = context.svc.prefs.update(context.user["user_id"], **{k: value(payload, k) for k in PREF_CHOICES})
    except ValueError as exc:
        async for e in show(server, thread, widgets.error_card(str(exc)), str(exc)):
            yield e
        return
    yield hidden_note(server, thread, context, f"Rozmówca zmienił preferencje formularzem: {prefs}")
    async for e in show(server, thread, widgets.prefs_saved_card(prefs), "Preferencje zapisane", sender, replace=True):
        yield e


# --- klient i pracownik ---
async def claim_open(server, thread, payload, sender, context: CkRequestContext) -> AsyncIterator[ThreadStreamEvent]:
    svc, actor = context.svc, context.actor
    claim = svc.claims.get_claim(str(payload.get("claim_id", "")), actor)  # RBAC + własność w serwisie
    staff = actor.can("claims:read_all")
    remember_facts(thread, active_claim_id=claim["claim_id"], active_order_id=claim["order_id"])
    card = widgets.claim_card(claim, claim["events"], me=actor.user_id, staff=staff)
    async for e in show(server, thread, card, f"Karta zgłoszenia {claim['claim_id']} ({claim['status_label']})"):
        yield e


# --- pracownik ---
async def claim_take(server, thread, payload, sender, context: CkRequestContext) -> AsyncIterator[ThreadStreamEvent]:
    svc, actor = context.svc, context.actor
    claim_id = str(payload.get("claim_id", ""))
    svc.claims.take(claim_id, actor)
    claim = svc.claims.get_claim(claim_id, actor)
    card = widgets.claim_card(claim, claim["events"], me=actor.user_id, staff=True)
    async for e in show(server, thread, card, f"Karta zgłoszenia {claim_id} ({claim['status_label']})", sender, replace=True):
        yield e


async def claim_decide(server, thread, payload, sender, context: CkRequestContext) -> AsyncIterator[ThreadStreamEvent]:
    svc, actor = context.svc, context.actor
    claim_id = str(payload.get("claim_id", ""))
    svc.claims.decide(claim_id, actor, value(payload, "decision", ""), value(payload, "reason", "") or "")
    claim = svc.claims.get_claim(claim_id, actor)
    card = widgets.claim_card(claim, claim["events"], me=actor.user_id, staff=True)
    async for e in show(server, thread, card, f"Karta zgłoszenia {claim_id} ({claim['status_label']})", sender, replace=True):
        yield e


ACTION_HANDLERS = {
    widgets.ORDER_OPEN: order_open,
    widgets.CLAIM_START: claim_start,
    widgets.CLAIM_CREATE: claim_create,
    widgets.CLAIM_OPEN: claim_open,
    widgets.CLAIM_TAKE: claim_take,
    widgets.CLAIM_DECIDE: claim_decide,
    widgets.PREFS_SAVE: prefs_save,
}

# Błędy domenowe, które pokazujemy użytkownikowi jako kartę błędu (reszta = błąd strumienia ChatKit).
USER_ERRORS = (ClaimError, PermissionDenied, ValueError)
