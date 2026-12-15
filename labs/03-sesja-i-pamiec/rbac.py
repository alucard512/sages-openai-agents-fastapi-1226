#!/usr/bin/env python3

from dataclasses import dataclass

# Mini RBAC: rola -> zestaw uprawnień. Stałe w kodzie (sekcja 5 planu).
CUSTOMER = "customer"
EMPLOYEE = "employee"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    CUSTOMER: frozenset({
        "orders:read_own",
        "claims:create_own",
        "claims:read_own",
        "chats:read_own",
        "prefs:write_own",
    }),
    EMPLOYEE: frozenset({
        "orders:read_all",
        "claims:read_all",
        "claims:review",
        "chats:read_own",
        "chats:read_all",
        "prefs:write_own",
        "confuzilla:use",
    }),
}


class PermissionDenied(Exception):
    """Brak uprawnienia - serwisy rzucają to zawsze, niezależnie od tego, czy wołają je narzędzia czy REST."""


@dataclass(frozen=True)
class Actor:
    """Kto wykonuje operację. Budowany z sesji logowania, nigdy z danych od klienta ani od modelu."""

    user_id: int
    role: str

    @property
    def perms(self) -> frozenset[str]:
        return ROLE_PERMISSIONS.get(self.role, frozenset())

    def can(self, perm: str) -> bool:
        return perm in self.perms

    def require(self, perm: str) -> None:
        if not self.can(perm):
            raise PermissionDenied(f"Brak uprawnienia: {perm}")
