#!/usr/bin/env python3

from typing import Annotated, Literal

from mcp.server.elicitation import CancelledElicitation, DeclinedElicitation
from mcp.server.mcpserver import AcceptedElicitation, Context, Elicit, ElicitationResult, MCPServer, Resolve
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field, create_model

from shop_mcp.identity import ShopContext
from shop_mcp.rules import TOOL_RULES

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
IDEMPOTENT_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
DECISION = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)

Kind = Literal["zwrot", "reklamacja"]
Status = Literal["received", "auto_review", "awaiting_human_review", "under_review", "accepted", "rejected"]


class Confirm(BaseModel):
    confirm: bool = Field(description="Potwierdzam decyzję")


class RejectReason(BaseModel):
    reason: str = Field(description="Uzasadnienie odrzucenia (wymagane)")


def supports_elicitation(ctx: Context) -> bool:
    """Czy klient zadeklarował elicitation w trybie form (bezpieczna degradacja: bez tego nie pytamy)."""
    caps = ctx.client_capabilities
    elicitation = caps.elicitation if caps is not None else None
    return elicitation is not None and (elicitation.form is not None or elicitation.url is None)


def answered(outcome) -> BaseModel | None:
    """Dane z odpowiedzi użytkownika albo None (nie pytano). Odmowa lub anulowanie -> ToolError."""
    if isinstance(outcome, (DeclinedElicitation, CancelledElicitation)):
        raise ToolError("Anulowano na prośbę użytkownika - nic nie zostało zmienione.")
    return outcome.data if isinstance(outcome, AcceptedElicitation) else None


# Elicitation przez resolvery (Elicit/Resolve): działa zarówno w starszych rewizjach protokołu (zapytanie w trakcie
# wywołania), jak i w >= 2026-07-28 (InputRequiredResult). Resolver zwraca None, gdy pytać nie trzeba.
Outcome = ElicitationResult[BaseModel]


def register_tools(mcp: MCPServer, shop: ShopContext) -> None:
    """Ręczne narzędzia MCP (Q4): cienka warstwa - tożsamość z tokenu, uprawnienie, wywołanie serwisu, audyt.

    Nazwy i parametry odpowiadają narzędziom agentów (shop_agents/tools*.py); pilnuje tego tests/test_mcp_parity.py.
    """

    # --- klient: zamówienia ---
    @mcp.tool(annotations=READ)
    async def get_user_orders() -> list[dict]:
        """Pobiera listę wszystkich zamówień aktualnego klienta (status, towar, kwota, numer przesyłki)."""
        return await shop.run("get_user_orders", lambda a, u: shop.svc.orders.get_user_orders(a))

    @mcp.tool(annotations=READ)
    async def get_order(order_id: int) -> dict:
        """Pobiera szczegóły i status zamówienia aktualnego klienta.

        Args:
            order_id: Numer zamówienia klienta.
        """
        return await shop.run("get_order", lambda a, u: shop.svc.orders.get_order(order_id, a))

    @mcp.tool(annotations=READ)
    async def get_tracking(tracking_id: str) -> dict:
        """Pobiera informacje o przesyłce (przewoźnik, lokalizacja, termin dostawy).

        Args:
            tracking_id: Numer śledzenia przesyłki w formacie "PL" + 9 cyfr, z zamówienia klienta.
        """
        return await shop.run("get_tracking", lambda a, u: shop.svc.orders.get_tracking(tracking_id, a))

    # --- wspólne: zasady, preferencje, wyszukiwanie rozmów ---
    @mcp.tool(annotations=READ)
    async def search_rules(query: str) -> list[dict]:
        """Wyszukuje zasady sklepu (zwroty, reklamacje, dostawa, płatności, anulowanie).

        Args:
            query: Pytanie lub słowa kluczowe, np. "termin zwrotu".
        """
        return await shop.run("search_rules", lambda a, u: shop.svc.faq.search(query))

    @mcp.tool(annotations=IDEMPOTENT_WRITE)
    async def update_preferences(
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
        return await shop.run(
            "update_preferences",
            lambda a, u: shop.svc.prefs.update(
                a.user_id, lang=lang, tone=tone, verbosity=verbosity, notify_channel=notify_channel
            ),
        )

    @mcp.tool(annotations=READ)
    async def search_my_chats(query: str, limit: int = 5, offset: int = 0) -> list[dict]:
        """Przeszukuje WCZEŚNIEJSZE rozmowy rozmówcy i zwraca fragmenty z datą i numerem czatu.

        Args:
            query: Słowa kluczowe, np. "paczka klawiatura".
            limit: Ile wyników zwrócić (1-20).
            offset: Ile wyników pominąć (stronicowanie).
        """
        return await shop.run(
            "search_my_chats",
            lambda a, u: shop.svc.chats.search(a, query, user_id=a.user_id, limit=limit, offset=offset),
        )

    # --- klient: zgłoszenia ---
    @mcp.tool(annotations=READ)
    async def get_user_claims() -> list[dict]:
        """Pobiera listę reklamacji i zwrotów aktualnego klienta wraz ze statusami."""
        return await shop.run("get_user_claims", lambda a, u: shop.svc.claims.list_claims(a))

    @mcp.tool(annotations=READ)
    async def get_claim_status(claim_id: str) -> dict:
        """Pobiera status zgłoszenia klienta i historię jego zdarzeń.

        Args:
            claim_id: Numer zgłoszenia, np. "R-2".
        """
        return await shop.run("get_claim_status", lambda a, u: shop.svc.claims.get_claim(claim_id, a))

    async def claim_form(order_id: int | None, kind: Kind | None, reason: str | None, ctx: Context):
        """Resolver: formularz z brakującymi polami zgłoszenia (pola znane są w nim wstępnie wypełnione)."""
        if (order_id is not None and kind and (reason or "").strip()) or not supports_elicitation(ctx):
            return None
        if not shop.can_see(TOOL_RULES, "create_claim"):
            return None  # bez uprawnień nie pytamy; odmowę zwróci shop.run()
        form = create_model(
            "ClaimForm",
            order_id=(int, Field(order_id if order_id is not None else ..., description="Numer zamówienia")),
            kind=(Kind, Field(kind or ..., description="Rodzaj zgłoszenia: zwrot albo reklamacja")),
            reason=(str, Field((reason or "").strip() or ..., description="Powód zgłoszenia")),
        )
        return Elicit("Uzupełnij dane zgłoszenia:", form)

    @mcp.tool(annotations=WRITE)
    async def create_claim(
        order_id: int | None = None, kind: Kind | None = None, reason: str | None = None,
        *, form: Annotated[Outcome, Resolve(claim_form)],
    ) -> dict:
        """Rejestruje zgłoszenie (zwrot lub reklamację) do dostarczonego zamówienia klienta.

        Zgłoszenie dostaje status "received" i jest automatycznie rozpatrywane w tle: łatwe zwroty bywają
        akceptowane od razu (wraz ze zwrotem pieniędzy), pozostałe trafiają do pracownika. Brakujące pola
        klient może uzupełnić w formularzu (elicitation).

        Args:
            order_id: Numer zamówienia klienta.
            kind: "zwrot" albo "reklamacja".
            reason: Krótki powód zgłoszenia podany przez klienta.
        """

        async def go(actor, user):
            o, k, r = order_id, kind, (reason or "").strip()
            data = answered(form)
            if data is not None:
                o, k, r = data.order_id, data.kind, data.reason.strip()
            if o is None or k is None or not r:
                raise ToolError("Podaj order_id, kind (zwrot/reklamacja) i reason.")
            claim = shop.svc.claims.create_claim(actor, o, k, r, None)
            shop.schedule_review([claim["claim_id"]])  # auto-review w tle, jak w /api i ChatKit
            return claim

        return await shop.run("create_claim", go)

    # --- pracownik ---
    @mcp.tool(annotations=READ)
    async def list_claims_queue(
        status: Status | None = None, user_id: int | None = None, limit: int = 10, offset: int = 0
    ) -> list[dict]:
        """Lista zgłoszeń wszystkich klientów (kolejka). Do rozpatrzenia: status "awaiting_human_review".

        Args:
            status: Filtr po statusie zgłoszenia (puste = wszystkie).
            user_id: Filtr po numerze klienta (puste = wszyscy).
            limit: Ile zgłoszeń zwrócić (1-100).
            offset: Ile pominąć (stronicowanie).
        """
        return await shop.run(
            "list_claims_queue", lambda a, u: shop.svc.claims.list_claims(a, status, user_id, limit, offset)
        )

    @mcp.tool(annotations=READ)
    async def get_claim(claim_id: str) -> dict:
        """Szczegóły zgłoszenia: powód, rekomendacja automatycznego review, przypisanie i historia zdarzeń.

        Args:
            claim_id: Numer zgłoszenia, np. "R-1".
        """
        return await shop.run("get_claim", lambda a, u: shop.svc.claims.get_claim(claim_id, a))

    @mcp.tool(annotations=WRITE)
    async def take_claim(claim_id: str) -> dict:
        """Przejmuje zgłoszenie oczekujące na pracownika (awaiting_human_review -> under_review) na swoje konto.

        Args:
            claim_id: Numer zgłoszenia.
        """
        return await shop.run("take_claim", lambda a, u: shop.svc.claims.take(claim_id, a))

    async def reject_reason(decision: str, reason: str, ctx: Context):
        """Resolver: odrzucenie bez uzasadnienia -> pytanie o powód."""
        if decision != "reject" or reason.strip() or not supports_elicitation(ctx):
            return None
        if not shop.can_see(TOOL_RULES, "decide_claim"):
            return None
        return Elicit("Odrzucenie zgłoszenia wymaga uzasadnienia.", RejectReason)

    async def accept_confirmation(claim_id: str, decision: str, ctx: Context):
        """Resolver: akceptacja uruchamia zwrot pieniędzy -> prośba o potwierdzenie z kwotą."""
        if decision != "accept" or not supports_elicitation(ctx) or not shop.can_see(TOOL_RULES, "decide_claim"):
            return None
        try:
            actor = shop.actor()
            claim = shop.svc.claims.get_claim(claim_id, actor)
            order = shop.svc.orders.get_order(claim["order_id"], actor)
        except Exception:  # noqa: BLE001 - brak zgłoszenia itp.: pytanie bez sensu, błąd zwróci samo narzędzie
            return None
        total = f"{order['total']:.2f} zł" if "total" in order else "kwota nieznana"
        return Elicit(
            f"Zaakceptować {claim['kind']} {claim_id} (zamówienie {claim['order_id']}, {total})? "
            "Zaakceptowany zwrot automatycznie uruchamia zwrot pieniędzy.",
            Confirm,
        )

    @mcp.tool(annotations=DECISION)
    async def decide_claim(
        claim_id: str, decision: Literal["accept", "reject"], reason: str = "",
        *, why: Annotated[Outcome, Resolve(reject_reason)], confirmation: Annotated[Outcome, Resolve(accept_confirmation)],
    ) -> dict:
        """Rozstrzyga przejęte przez siebie zgłoszenie. Zaakceptowany zwrot automatycznie uruchamia zwrot pieniędzy.

        Wolno wywołać DOPIERO po wyraźnej decyzji pracownika. Serwer prosi o potwierdzenie (elicitation).

        Args:
            claim_id: Numer zgłoszenia przejętego przez tego pracownika.
            decision: "accept" albo "reject".
            reason: Uzasadnienie (wymagane przy odrzuceniu).
        """

        async def go(actor, user):
            text = reason.strip()
            asked_reason = answered(why)
            if asked_reason is not None:
                text = asked_reason.reason.strip()
            if decision == "reject" and not text:
                raise ToolError("Odrzucenie wymaga uzasadnienia (reason).")
            # Brak elicitation u klienta: zgodę na wywołanie (destructiveHint) daje jego własne potwierdzanie narzędzi.
            confirmed = answered(confirmation)
            if confirmed is not None and not confirmed.confirm:
                raise ToolError("Decyzja anulowana przez użytkownika - zgłoszenie nie zostało zaakceptowane.")
            return shop.svc.claims.decide(claim_id, actor, decision, text)

        return await shop.run("decide_claim", go)

    @mcp.tool(annotations=READ)
    async def get_customer_orders(user_id: int, limit: int = 10, offset: int = 0) -> list[dict]:
        """Zamówienia wskazanego klienta (do weryfikacji zgłoszenia).

        Args:
            user_id: Numer klienta.
            limit: Ile zamówień zwrócić.
            offset: Ile pominąć.
        """
        return await shop.run(
            "get_customer_orders", lambda a, u: shop.svc.orders.get_user_orders(a, user_id, limit, offset)
        )

    @mcp.tool(annotations=READ)
    async def search_chats(query: str, user_id: int | None = None, limit: int = 5, offset: int = 0) -> list[dict]:
        """Przeszukuje rozmowy klientów (fragmenty z datą, numerem czatu i właścicielem).

        Args:
            query: Słowa kluczowe.
            user_id: Ogranicz do jednego klienta (puste = wszyscy).
            limit: Ile wyników zwrócić (1-20).
            offset: Ile pominąć.
        """
        return await shop.run(
            "search_chats",
            lambda a, u: shop.svc.chats.search(a, query, user_id=user_id, limit=limit, offset=offset),
        )
