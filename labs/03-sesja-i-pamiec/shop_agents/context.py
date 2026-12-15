#!/usr/bin/env python3

from dataclasses import asdict, dataclass, field
from typing import Any

from rbac import Actor
from services.container import Services


@dataclass
class ConversationFacts:
    """Fakty z rozmowy - JEDEN obiekt współdzielony przez triage, handoffy i agentów-jako-narzędzia.

    Zapisywany per czat w SQLite (chat_state) i wstrzykiwany do instrukcji, więc przeżywa
    skracanie historii (SessionSettings.limit).
    """

    active_order_id: int | None = None
    active_claim_id: str | None = None
    issue: str | None = None
    notes: list[str] = field(default_factory=list)
    confuzilla: bool = False  # przełącznik czatu pracownika: narzędzia serwera MCP Confuzilla (nie trafia do instrukcji)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ConversationFacts":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def describe(self) -> str:
        """Linie do bloku instrukcji; pusty string, gdy nic nie wiemy."""
        lines = []
        if self.active_order_id is not None:
            lines.append(f"- aktywne zamówienie: {self.active_order_id}")
        if self.active_claim_id:
            lines.append(f"- aktywne zgłoszenie: {self.active_claim_id}")
        if self.issue:
            lines.append(f"- problem zgłoszony przez klienta: {self.issue}")
        lines += [f"- notatka: {n}" for n in self.notes]
        return "\n".join(lines)


@dataclass
class AppContext:
    """Kontekst wykonania. Model go nie widzi - dostaje tylko to, co wstrzykną instrukcje i zwrócą narzędzia."""

    user: dict  # profil: konto + lang/tone/verbosity/notify_channel (update_preferences go aktualizuje)
    actor: Actor
    chat_id: str
    svc: Services
    facts: ConversationFacts = field(default_factory=ConversationFacts)
    notifications: list[dict] = field(default_factory=list)  # niedoręczone zmiany statusu zgłoszeń
    new_claims: list[str] = field(default_factory=list)  # zgłoszenia z tej tury -> auto-review w tle
    calls: list[str] = field(default_factory=list)  # nazwy wywołanych narzędzi (logi, testy)
    ck: Any = None  # AgentContext ChatKit (tylko wersja ChatKit): strumień widgetów i workflow
