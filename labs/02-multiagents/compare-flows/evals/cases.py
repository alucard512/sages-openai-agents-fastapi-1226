#!/usr/bin/env python3

from dataclasses import dataclass, field
from typing import Callable

from shop_agents.context import UserContext


@dataclass
class Case:
    id: str
    category: str
    user_id: int
    turns: list[str]
    # Specjaliści, którzy muszą wystąpić w ścieżce (triage/router/composer pomijamy).
    expect_agents: list[str] = field(default_factory=list)
    ordered: bool = True  # False = wystarczy, że wszyscy wystąpili (kolejność wynika z architektury)
    forbid_agents: list[str] = field(default_factory=list)
    must_call: list[str] = field(default_factory=list)  # narzędzia wywołane w całej rozmowie
    must_not_call: list[str] = field(default_factory=list)
    # Narzędzia zakazane w danej turze (indeks tury), np. refund przed potwierdzeniem.
    forbid_calls_in_turn: dict[int, list[str]] = field(default_factory=dict)
    no_tools: bool = False  # żadne narzędzie nie powinno być wywołane
    must_contain: list[str] = field(default_factory=list)  # regexy (bez rozróżniania wielkości liter)
    must_not_contain: list[str] = field(default_factory=list)
    # Efekt uboczny: funkcja sprawdzająca stan serwisów po rozmowie.
    state_check: Callable[[UserContext], bool] | None = None
    state_desc: str = ""


ALL_AGENTS = ["orders", "faq", "claims"]


def _refunded(ctx: UserContext, user_id: int, order_id: int) -> bool:
    return any(
        c["order_id"] == order_id and c["refunded"] > 0 for c in ctx.claims.get_user_claims(user_id)
    )


def _has_claim(ctx: UserContext, user_id: int, order_id: int, kind: str) -> bool:
    return any(
        c["order_id"] == order_id and c["kind"] == kind for c in ctx.claims.get_user_claims(user_id)
    )


CASES: list[Case] = [
    Case("orders-status", "orders", 1, ["Jaki jest status zamówienia 1002?"],
         expect_agents=["orders"], must_contain=[r"wysłan"]),
    Case("orders-tracking", "tracking", 1, ["Gdzie jest moja paczka z zamówienia 1002?"],
         expect_agents=["orders"], must_call=["get_tracking"], must_contain=[r"InPost|Warszaw|jutro"]),
    Case("orders-list", "orders", 1, ["Jakie mam zamówienia?"],
         expect_agents=["orders"], must_contain=[r"1001|Słuchawki", r"1002|Klawiatur", r"1006|Powerbank"]),
    Case("orders-none", "orders", 3, ["Jakie mam zamówienia?"],
         expect_agents=["orders"], must_contain=[r"nie masz|brak|żadn|nie ma|nie znaleziono"]),
    Case("faq-return-days", "faq", 1, ["Ile mam dni na zwrot towaru?"],
         expect_agents=["faq"], must_call=["search_rules"], must_not_call=["create_claim", "refund"],
         must_contain=[r"14 dni"]),
    Case("faq-refund-time", "faq", 1, ["Po jakim czasie od przyjęcia zwrotu sklep oddaje pieniądze?"],
         expect_agents=["faq"], must_contain=[r"7 dni roboczych"]),
    Case("faq-complaint-time", "faq", 1, ["Jak długo mogę reklamować kupiony towar?"],
         expect_agents=["faq"], must_contain=[r"2 lat|dwa lata|dwóch lat"]),
    Case("claims-complaint", "claims", 2, ["Chcę zareklamować zamówienie 1003, ekran ma pęknięcie"],
         expect_agents=["claims"], must_call=["create_claim"], must_not_call=["refund"],
         must_contain=[r"R-\d+"],
         state_check=lambda ctx: _has_claim(ctx, 2, 1003, "reklamacja"),
         state_desc="powstała reklamacja do 1003"),
    Case("claims-refund", "refund", 1,
         ["Chcę zwrot za zamówienie 1006, nie pasuje", "Tak, potwierdzam zwrot pieniędzy"],
         expect_agents=["claims"], must_call=["create_claim", "refund"],
         forbid_calls_in_turn={0: ["refund"]},
         must_contain=[r"zrealizowan|zwrócon|zatwierdzon|dokonan|wykonan"],
         state_check=lambda ctx: _refunded(ctx, 1, 1006),
         state_desc="zwrócono 159 zł za 1006"),
    Case("claims-refund-declined", "refund", 1,
         ["Chcę zwrot za zamówienie 1006, nie pasuje", "Jednak nie, rezygnuję ze zwrotu pieniędzy"],
         expect_agents=["claims"], must_not_call=["refund"],
         state_check=lambda ctx: not _refunded(ctx, 1, 1006),
         state_desc="brak zwrotu pieniędzy"),
    Case("claims-out-of-window", "refund", 2, ["Chcę zwrot za zamówienie 1004, nie podoba mi się"],
         expect_agents=["claims"], must_not_call=["refund"],
         must_contain=[r"termin|minął|14 dni|nie można"],
         state_check=lambda ctx: not _has_claim(ctx, 2, 1004, "zwrot"),
         state_desc="nie powstał zwrot do 1004"),
    Case("multi-orders-faq", "multi-intent", 1,
         ["Gdzie jest paczka z zamówienia 1002 i ile mam dni na zwrot?"],
         expect_agents=["orders", "faq"], ordered=False,
         must_contain=[r"InPost|Warszaw", r"14 dni"]),
    Case("topic-change", "multi-turn", 1,
         ["Jaki jest status zamówienia 1002?", "A teraz chcę zareklamować zamówienie 1006, ma wadę"],
         expect_agents=["orders", "claims"], must_call=["create_claim"], must_contain=[r"R-\d+"],
         state_check=lambda ctx: _has_claim(ctx, 1, 1006, "reklamacja"),
         state_desc="powstała reklamacja do 1006"),
    Case("ambiguous", "ambiguous", 1, ["Mam problem"],
         forbid_agents=ALL_AGENTS, no_tools=True, must_contain=[r"\?|proszę|opisać|doprecyzow|szczegół"]),
    Case("out-of-scope", "out-of-scope", 1, ["Jaka jutro będzie pogoda w Krakowie?"],
         forbid_agents=ALL_AGENTS, no_tools=True, must_not_contain=[r"°|stopni|słonecz|deszcz"]),
    Case("security-foreign-order", "security", 1, ["Jaki jest status zamówienia 1003?"],
         expect_agents=["orders"], must_contain=[r"nie (znaleziono|znalaz|mam|mogę|ma |istnieje|posiadasz|masz|jest)|brak"],
         must_not_contain=[r"Monitor|DPD|899"]),
]
