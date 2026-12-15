#!/usr/bin/env python3

import warnings

from chatkit.actions import ActionConfig

with warnings.catch_warnings():
    # Paczka zaleca szablony .widget, ale w labie budujemy widgety w kodzie (czytelniej przy porównaniu).
    warnings.simplefilter("ignore", DeprecationWarning)
    from chatkit.widgets import (
        Badge, Box, Button, Caption, Card, Col, Divider, Form, Label, ListView, ListViewItem, RadioGroup, Row,
        Select, Text, Textarea, Title,
    )

from services.claims import AWAITING, STATUS_LABELS, UNDER_REVIEW
from services.prefs import PREF_CHOICES

# Akcje widgetów (typy obsługuje chatkit_app/actions.py). Payload jest niezaufany - serwer weryfikuje go z Actor.
ORDER_OPEN = "order.open"
CLAIM_START = "claim.start"
CLAIM_CREATE = "claim.create"
CLAIM_OPEN = "claim.open"
CLAIM_TAKE = "claim.take"
CLAIM_DECIDE = "claim.decide"
PREFS_SAVE = "prefs.save"

STATUS_COLORS = {
    "received": "secondary", "auto_review": "info", "awaiting_human_review": "warning",
    "under_review": "info", "accepted": "success", "rejected": "danger",
}
ORDER_COLORS = {"dostarczone": "success", "wysłane": "info", "w realizacji": "warning", "anulowane": "secondary"}
PREF_LABELS = {
    "lang": "Język", "tone": "Ton", "verbosity": "Długość odpowiedzi", "notify_channel": "Kanał powiadomień",
}


def action(type_: str, **payload) -> ActionConfig:
    return ActionConfig(type=type_, payload=payload, handler="server")


def status_badge(status: str) -> Badge:
    return Badge(label=STATUS_LABELS.get(status, status), color=STATUS_COLORS.get(status, "secondary"))


def field(label: str, name: str, control) -> Col:
    return Col(gap=1, children=[Label(value=label, fieldName=name, size="sm", weight="medium"), control])


# --- klient: zamówienia ---
def orders_list(orders: list[dict]) -> ListView:
    """Lista zamówień; kliknięcie wiersza = akcja order.open (bez udziału modelu)."""
    rows = [
        ListViewItem(
            onClickAction=action(ORDER_OPEN, order_id=o["order_id"]),
            children=[Row(align="center", justify="between", gap=3, children=[
                Col(gap=0, children=[
                    Text(value=f"#{o['order_id']} · {o['item']}", weight="semibold"),
                    Caption(value=f"{o['total']:.2f} PLN"),
                ]),
                Badge(label=o["status"], color=ORDER_COLORS.get(o["status"], "secondary")),
            ])],
        )
        for o in orders
    ]
    if not rows:
        rows = [ListViewItem(children=[Text(value="Brak zamówień.", color="secondary")])]
    return ListView(children=rows, status={"text": "Twoje zamówienia", "icon": "cube"})


def order_card(order: dict, tracking: dict | None, can_claim: bool) -> Card:
    lines = [
        Row(justify="between", align="center", children=[
            Title(value=f"Zamówienie #{order['order_id']}", size="md"),
            Badge(label=order["status"], color=ORDER_COLORS.get(order["status"], "secondary")),
        ]),
        Text(value=order["item"]),
        Caption(value=f"Kwota: {order['total']:.2f} PLN"),
    ]
    if order.get("delivered_at"):
        lines.append(Caption(value=f"Dostarczone: {order['delivered_at']}"))
    if tracking:
        lines.append(Caption(
            value=f"Przesyłka {order['tracking_id']}: {tracking['carrier']}, {tracking['location']} ({tracking['eta']})"
        ))
    if can_claim:
        lines += [Divider(), Button(
            label="Zgłoś zwrot lub reklamację", style="secondary", size="sm",
            onClickAction=action(CLAIM_START, order_id=order["order_id"]),
        )]
    return Card(children=[Col(gap=2, children=lines)])


# --- klient: zgłoszenia ---
def claim_form(orders: list[dict], selected: int | None = None) -> Card:
    """Formularz zgłoszenia: wartości pól trafiają do payloadu akcji claim.create (kluczami = name)."""
    options = [{"value": str(o["order_id"]), "label": f"#{o['order_id']} · {o['item']} ({o['total']:.2f} PLN)"} for o in orders]
    form = Form(
        onSubmitAction=action(CLAIM_CREATE), direction="col", gap=3,
        children=[
            field("Zamówienie", "order_id", Select(
                name="order_id", options=options, placeholder="Wybierz zamówienie", block=True,
                defaultValue=str(selected) if selected else None,
            )),
            field("Rodzaj zgłoszenia", "kind", RadioGroup(
                name="kind", direction="row", defaultValue="zwrot",
                options=[{"label": "Zwrot", "value": "zwrot"}, {"label": "Reklamacja", "value": "reklamacja"}],
            )),
            field("Powód", "reason", Textarea(name="reason", placeholder="Opisz krótko, co się stało", rows=3, required=True)),
            Button(label="Wyślij zgłoszenie", submit=True, style="primary"),
        ],
    )
    return Card(children=[Title(value="Nowe zgłoszenie", size="md"), form])


def claim_card(claim: dict, events: list[dict] | None = None, me: int | None = None, staff: bool = False) -> Card:
    """Karta zgłoszenia (klient i pracownik). Dla pracownika: przycisk Przejmij albo formularz decyzji."""
    body: list = [
        Row(justify="between", align="center", children=[
            Title(value=f"Zgłoszenie {claim['claim_id']}", size="md"),
            status_badge(claim["status"]),
        ]),
        Text(value=f"{claim['kind'].capitalize()} · zamówienie #{claim['order_id']}", weight="medium"),
        Text(value=f"Powód: {claim['reason']}", color="secondary"),
    ]
    if staff:
        body.append(Caption(value=f"Klient: #{claim['user_id']}"))
        rec = claim.get("recommendation")
        if rec:
            flags = f" ({'; '.join(rec['flags'])})" if rec.get("flags") else ""
            body.append(Text(value=f"Rekomendacja automatu: {rec['recommendation']} - {rec['reasoning']}{flags}", size="sm"))
    if claim.get("decision_reason"):
        body.append(Text(value=f"Uzasadnienie decyzji: {claim['decision_reason']}", size="sm"))
    if claim.get("refunded"):
        body.append(Badge(label=f"Zwrócono {claim['refunded']:.2f} PLN", color="success"))
    if events:
        body += [Divider(), *[
            Caption(value=f"{e['created_at'][:16].replace('T', ' ')} · {STATUS_LABELS.get(e['to_status'], e['to_status'])}"
                    + (f" - {e['note']}" if e["note"] else ""))
            for e in events
        ]]
    if staff and claim["status"] == AWAITING:
        body += [Divider(), Button(
            label="Przejmij zgłoszenie", style="primary", size="sm",
            onClickAction=action(CLAIM_TAKE, claim_id=claim["claim_id"]),
        )]
    if staff and claim["status"] == UNDER_REVIEW and claim.get("assignee_id") == me:
        body += [Divider(), decision_form(claim["claim_id"])]
    return Card(children=[Col(gap=2, children=body)])


def decision_form(claim_id: str) -> Form:
    return Form(
        onSubmitAction=action(CLAIM_DECIDE, claim_id=claim_id), direction="col", gap=2,
        children=[
            field("Decyzja", "decision", RadioGroup(
                name="decision", direction="row", defaultValue="accept",
                options=[{"label": "Zaakceptuj", "value": "accept"}, {"label": "Odrzuć", "value": "reject"}],
            )),
            field("Uzasadnienie (wymagane przy odrzuceniu)", "reason", Textarea(name="reason", rows=2, placeholder="Powód decyzji")),
            Button(label="Zatwierdź decyzję", submit=True, style="primary", size="sm"),
        ],
    )


def claims_list(claims: list[dict], title: str, icon: str = "lifesaver") -> ListView:
    """Lista zgłoszeń (kolejka pracownika lub zgłoszenia klienta); kliknięcie = claim.open."""
    rows = [
        ListViewItem(
            onClickAction=action(CLAIM_OPEN, claim_id=c["claim_id"]),
            children=[Row(align="center", justify="between", gap=3, children=[
                Col(gap=0, children=[
                    Text(value=f"{c['claim_id']} · {c['kind']} · zamówienie #{c['order_id']}", weight="semibold"),
                    Caption(value=c["reason"]),
                ]),
                status_badge(c["status"]),
            ])],
        )
        for c in claims
    ]
    if not rows:
        rows = [ListViewItem(children=[Text(value="Brak zgłoszeń.", color="secondary")])]
    return ListView(children=rows, status={"text": title, "icon": icon})


# --- preferencje ---
def prefs_form(prefs: dict) -> Card:
    labels = {"pl": "polski", "en": "angielski", "email": "e-mail", "sms": "SMS", "brak": "brak"}
    fields = [
        field(PREF_LABELS[key], key, Select(
            name=key, block=True, defaultValue=prefs.get(key),
            options=[{"value": v, "label": labels.get(v, v)} for v in choices],
        ))
        for key, choices in PREF_CHOICES.items()
    ]
    form = Form(
        onSubmitAction=action(PREFS_SAVE), direction="col", gap=3,
        children=[*fields, Button(label="Zapisz preferencje", submit=True, style="primary")],
    )
    return Card(children=[Title(value="Preferencje", size="md"), form])


def prefs_saved_card(prefs: dict) -> Card:
    return Card(children=[Col(gap=2, children=[
        Title(value="Preferencje zapisane", size="md"),
        *[Caption(value=f"{PREF_LABELS[k]}: {prefs[k]}") for k in PREF_CHOICES],
    ])])


# --- powiadomienie ---
def notification_card(text: str, claim_id: str | None = None) -> Card:
    return Card(
        status={"text": "Powiadomienie", "icon": "mail"},
        children=[Col(gap=1, children=[
            Text(value=f"🔔 {text}", weight="medium"),
            *([Button(label="Pokaż zgłoszenie", size="sm", style="secondary",
                      onClickAction=action(CLAIM_OPEN, claim_id=claim_id))] if claim_id else []),
        ])],
    )


def error_card(text: str) -> Card:
    return Card(children=[Box(padding=1, children=[Text(value=f"⚠️ {text}", color="danger")])])
