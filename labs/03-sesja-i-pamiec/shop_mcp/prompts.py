#!/usr/bin/env python3

from mcp.server.mcpserver import MCPServer

from shop_mcp.identity import ShopContext


def register_prompts(mcp: MCPServer, shop: ShopContext) -> None:
    """Prompty = gotowe workflow; w Claude Code stają się komendami /mcp__shop__<nazwa>."""

    @mcp.prompt(title="Zgłoś zwrot lub reklamację", description="Prowadzi przez zgłoszenie zwrotu do zamówienia")
    def zglos_zwrot(order_id: int, powod: str) -> str:
        return (
            f"Chcę zgłosić zwrot zamówienia {order_id}. Powód: {powod}.\n"
            f"1. Sprawdź zamówienie narzędziem get_order (status, data dostarczenia).\n"
            f"2. Sprawdź zasady zwrotu narzędziem search_rules i podaj mi je krótko.\n"
            f"3. Jeśli zamówienie spełnia warunki, zarejestruj zgłoszenie narzędziem create_claim "
            f"(order_id={order_id}, kind=\"zwrot\", reason podany powyżej) i podaj numer zgłoszenia.\n"
            f"Nie obiecuj zwrotu pieniędzy - zgłoszenie jest rozpatrywane automatycznie lub przez pracownika."
        )

    @mcp.prompt(title="Status moich zgłoszeń", description="Podsumowanie zgłoszeń klienta")
    def status_zgloszen() -> str:
        return (
            "Pobierz moje zgłoszenia narzędziem get_user_claims i podsumuj je w tabeli: numer, zamówienie, rodzaj, "
            "status (po polsku, z pola status_label). Dla zgłoszeń oczekujących wyjaśnij, na co czekają."
        )

    @mcp.prompt(title="Przegląd kolejki zgłoszeń", description="Pracownik: kolejka zgłoszeń z rekomendacjami review")
    def przeglad_kolejki() -> str:
        return (
            "Pobierz kolejkę narzędziem list_claims_queue ze statusem awaiting_human_review. Dla każdego zgłoszenia "
            "pobierz szczegóły narzędziem get_claim i przedstaw: numer, rodzaj, kwotę zamówienia, powód klienta oraz "
            "rekomendację automatycznego review (z flagami). Niczego nie przejmuj ani nie rozstrzygaj - "
            "czekaj na moją decyzję."
        )
