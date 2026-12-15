#!/usr/bin/env python3

from dataclasses import dataclass, field

from services.claims import ClaimService
from services.faq import FaqService
from services.orders import OrderService
from services.users import UserService


@dataclass
class UserContext:
    """Kontekst wykonania - tożsamość i serwisy. Model ich nie widzi ani nie zmienia."""

    user_id: int
    users: UserService
    orders: OrderService
    faq: FaqService
    claims: ClaimService
    # Nazwy wywołanych narzędzi (liści) - widoczne także wewnątrz agentów jako narzędzi.
    calls: list[str] = field(default_factory=list)


def make_context(user_id: int) -> UserContext:
    """Świeże serwisy na każdy przebieg (refund mutuje stan reklamacji)."""
    orders = OrderService()
    return UserContext(
        user_id=user_id,
        users=UserService(),
        orders=orders,
        faq=FaqService(),
        claims=ClaimService(orders),
    )
