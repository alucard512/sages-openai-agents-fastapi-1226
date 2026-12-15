#!/usr/bin/env python3

from dataclasses import dataclass

from db import Database
from services.auth import AuthService
from services.chats import ChatService
from services.claims import ClaimService
from services.faq import FaqService
from services.orders import OrderService
from services.prefs import PrefsService
from services.users import UserService


@dataclass
class Services:
    """Komplet serwisów aplikacji (composition root: deps.py, run_chat.py, testy)."""

    db: Database
    prefs: PrefsService
    users: UserService
    orders: OrderService
    faq: FaqService
    claims: ClaimService
    chats: ChatService
    auth: AuthService


def build_services(db: Database) -> Services:
    prefs = PrefsService(db)
    orders = OrderService()
    return Services(
        db=db,
        prefs=prefs,
        users=UserService(prefs),
        orders=orders,
        faq=FaqService(),
        claims=ClaimService(db, orders),
        chats=ChatService(db),
        auth=AuthService(db),
    )
