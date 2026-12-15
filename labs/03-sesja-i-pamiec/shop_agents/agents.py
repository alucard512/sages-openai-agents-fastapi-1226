#!/usr/bin/env python3

import os
from dataclasses import dataclass, field
from typing import Literal

from agents import Agent, handoff
from dotenv import load_dotenv
from pydantic import BaseModel

from shop_agents.confuzilla import HINT as CONFUZILLA_HINT, UNAVAILABLE_HINT
from shop_agents.instructions import instructions
from shop_agents.tools import (
    COMMON_TOOLS, create_claim, get_claim_status, get_order, get_tracking, get_user_claims,
    get_user_orders, search_rules,
)
from shop_agents.tools_staff import STAFF_TOOLS

load_dotenv()

# Jeden model dla wszystkich agentów.
MODEL = os.environ["OPENAI_MODEL"]


@dataclass
class Extras:
    """Dodatkowe narzędzia i wskazówka w instrukcji dla jednego agenta (wersja ChatKit dokłada narzędzia-widgety)."""

    tools: list = field(default_factory=list)
    hint: str = ""


ExtrasMap = dict[str, Extras]  # klucze: triage, orders, claims, staff

# --- agenci klienta (hybryda: triage + handoffy + faq jako narzędzie) ---

TRIAGE = """Jesteś agentem triage w sklepie internetowym i rozmawiasz z klientem.
- Pytania o ZASADY i terminy sklepu (zwroty, reklamacje, dostawa, płatności) - także ogólne pytania typu
  "ile trwa zwrot środków" - obsługujesz sam narzędziem check_policy_rules.
- Status zamówień i dostaw: przekaż rozmowę do orders.
- Gdy klient chce coś zgłosić (reklamacja lub zwrot do konkretnego zamówienia) albo pyta o status swojego
  zgłoszenia: przekaż rozmowę do claims.
- Pytania o to, co było w poprzednich rozmowach: użyj search_my_chats.
- Zmiany języka, tonu, długości odpowiedzi i kanału kontaktu zapisujesz sam narzędziem update_preferences.
Jeśli pytanie dotyczy zasad ORAZ zamówienia lub zgłoszenia, najpierw sprawdź zasady narzędziem,
a potem przekaż rozmowę do właściwego specjalisty.
Jeśli pytanie jest niejasne, dopytaj klienta jednym krótkim pytaniem. Jeśli nie dotyczy sklepu, grzecznie odmów."""

# Specjalista przejmuje rozmowę po triage - ma uwzględnić zasady, które triage już sprawdził.
SPECIALIST_EXTRA = """Jeśli w rozmowie są już wyniki sprawdzenia zasad (check_policy_rules), uwzględnij je w odpowiedzi
razem z odpowiedzią na swoją część pytania."""

ORDERS = """Jesteś agentem statusów zamówień i dostaw w sklepie internetowym.
Do sprawdzania zamówienia i przesyłki używaj narzędzi. Nie zgaduj ani nie wymyślaj numerów (np. tracking_id) -
weź je z wyniku narzędzia. Jeśli narzędzie zwróci błąd, poinformuj o tym klienta.
Nie rejestrujesz zgłoszeń i nie wyjaśniasz ogólnych zasad sklepu."""

CLAIMS = """Jesteś agentem reklamacji i zwrotów w sklepie internetowym.
1. Zgłoszenie (zwrot lub reklamację) rejestrujesz narzędziem create_claim. Wymaga numeru zamówienia i powodu.
   Powód wystarczy w dowolnej formie podanej przez klienta (np. "nie pasuje", "uszkodzony") - dopytaj tylko wtedy,
   gdy klient nie podał ani numeru zamówienia, ani żadnego powodu. Serwis sam sprawdza terminy i własność
   zamówienia; gdy zwróci błąd, wyjaśnij go klientowi i NIE ponawiaj zgłoszenia.
2. Po przyjęciu podaj numer zgłoszenia i status. Zgłoszenie jest rozpatrywane automatycznie: łatwe zwroty system
   akceptuje od razu i sam zwraca pieniądze, pozostałe zgłoszenia rozpatruje pracownik. Nie obiecuj wyniku
   i nie twierdź, że pieniądze zostały zwrócone, dopóki status tego nie potwierdzi.
3. Statusy zgłoszeń sprawdzasz narzędziami get_user_claims i get_claim_status; podawaj klientowi polską etykietę
   statusu (status_label).
Nie sprawdzasz statusów przesyłek i nie wyjaśniasz ogólnych zasad sklepu."""

FAQ = """Jesteś agentem zasad sklepu internetowego (zwroty, reklamacje, dostawa, płatności, anulowanie).
Odpowiadaj wyłącznie na podstawie wyników narzędzia search_rules; jeśli niczego nie znajdziesz, powiedz to wprost."""


def _hint(extras: ExtrasMap | None, key: str) -> tuple[list, str]:
    e = (extras or {}).get(key)
    return (list(e.tools), e.hint) if e else ([], "")


def make_orders(extra: str = "", extra_tools: list | None = None) -> Agent:
    return Agent(
        name="orders",
        instructions=instructions(ORDERS, extra),
        handoff_description="Status zamówień i dostaw",
        tools=[get_user_orders, get_order, get_tracking, *COMMON_TOOLS, *(extra_tools or [])],
        model=MODEL,
    )


def make_claims(extra: str = "", extra_tools: list | None = None) -> Agent:
    return Agent(
        name="claims",
        instructions=instructions(CLAIMS, extra),
        handoff_description="Reklamacje i zwroty pieniędzy",
        tools=[create_claim, get_user_claims, get_claim_status, *COMMON_TOOLS, *(extra_tools or [])],
        model=MODEL,
    )


def make_faq() -> Agent:
    return Agent(
        name="faq",
        instructions=instructions(FAQ, notify=False),
        handoff_description="Zasady zamówień i zwrotów",
        tools=[search_rules],
        model=MODEL,
    )


def make_triage(extras: ExtrasMap | None = None) -> Agent:
    """Punkt wejścia klienta. Każde wywołanie zwraca nowych agentów (handoffy trzymają referencje)."""
    (t_tools, t_hint), (o_tools, o_hint), (c_tools, c_hint) = (_hint(extras, k) for k in ("triage", "orders", "claims"))
    return Agent(
        name="triage",
        instructions=instructions(TRIAGE, t_hint),
        handoffs=[
            handoff(make_orders(f"{SPECIALIST_EXTRA}\n{o_hint}".strip(), o_tools), tool_description_override="Status zamówień i dostaw"),
            handoff(make_claims(f"{SPECIALIST_EXTRA}\n{c_hint}".strip(), c_tools), tool_description_override="Reklamacje i zwroty pieniędzy"),
        ],
        tools=[make_faq().as_tool("check_policy_rules", "Zasady zamówień i zwrotów"), *COMMON_TOOLS, *t_tools],
        model=MODEL,
    )


# --- agent pracownika ---

STAFF = """Jesteś asystentem pracownika obsługi sklepu internetowego. Pomagasz rozpatrywać zgłoszenia klientów.
- Kolejkę zgłoszeń czekających na człowieka pobierasz list_claims_queue (status awaiting_human_review),
  szczegóły i rekomendację automatycznego review - get_claim.
- Zgłoszenie najpierw przejmujesz (take_claim), dopiero potem rozstrzygasz (decide_claim). Decyzję accept/reject
  wykonujesz WYŁĄCZNIE po wyraźnej decyzji pracownika; odrzucenie wymaga uzasadnienia. Rekomendacja automatu
  jest tylko wskazówką, nie decyzją.
- Dane klienta weryfikujesz get_customer_orders, a jego dawne rozmowy przeszukujesz search_chats.
Zaakceptowany zwrot automatycznie uruchamia zwrot pieniędzy - zaznacz to pracownikowi przed decyzją.
Gdy narzędzie zwróci błąd (np. brak uprawnień, zgłoszenie przejęte przez kogoś innego), przekaż go wprost."""


def make_staff(
    extras: ExtrasMap | None = None, mcp_servers: list | None = None, confuzilla_error: str | None = None,
) -> Agent:
    """mcp_servers: serwery MCP tej tury (Confuzilla, gdy pracownik włączył ją w czacie); confuzilla_error: powód awarii."""
    s_tools, s_hint = _hint(extras, "staff")
    if mcp_servers:
        s_hint = f"{s_hint}\n{CONFUZILLA_HINT}".strip()
    elif confuzilla_error:
        s_hint = f"{s_hint}\n{UNAVAILABLE_HINT.format(reason=confuzilla_error)}".strip()
    return Agent(
        name="staff",
        instructions=instructions(STAFF, s_hint),
        tools=[*STAFF_TOOLS, *COMMON_TOOLS_STAFF, *s_tools],
        mcp_servers=list(mcp_servers or []),
        model=MODEL,
    )


# Pracownik ma te same wspólne narzędzia, ale bez search_my_chats (ma search_chats z filtrem klienta).
COMMON_TOOLS_STAFF = [t for t in COMMON_TOOLS if t.name != "search_my_chats"]


# --- agent automatycznego review ---

class ReviewRecommendation(BaseModel):
    recommendation: Literal["accept", "reject", "unclear"]
    reasoning: str
    flags: list[str]


REVIEWER = """Jesteś agentem wstępnej oceny zgłoszeń (zwroty i reklamacje) w sklepie internetowym.
Dostajesz JSON ze zgłoszeniem i zamówieniem. Oceń, czy zgłoszenie jest zasadne i spójne
(opis powodu vs towar, terminy, kwota). Nie podejmujesz decyzji - przygotowujesz rekomendację dla pracownika:
- recommendation: accept (zasadne), reject (niezasadne) albo unclear (brakuje informacji),
- reasoning: 1-3 zdania po polsku,
- flags: krótkie ostrzeżenia dla pracownika (np. "wysoka kwota", "powód ogólnikowy"); może być pusta lista."""


def make_reviewer() -> Agent:
    return Agent(name="reviewer", instructions=REVIEWER, output_type=ReviewRecommendation, model=MODEL)
