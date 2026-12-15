#!/usr/bin/env python3

from agents import SQLiteSession

from rbac import Actor
from services.container import Services
from shop_agents.context import AppContext, ConversationFacts


def session_for(svc: Services, user_id: int, chat_id: str) -> SQLiteSession:
    """Sesja SDK per (user, czat) w tym samym pliku co reszta danych. user_id jest częścią klucza (D1)."""
    return SQLiteSession(f"u{user_id}:{chat_id}", svc.db.path)


def prepare_context(svc: Services, user: dict, chat_id: str) -> AppContext:
    """Początek tury: fakty czatu i niedoręczone powiadomienia (dla klienta) z bazy."""
    return AppContext(
        user=dict(user),
        actor=Actor(user_id=user["user_id"], role=user["role"]),
        chat_id=chat_id,
        svc=svc,
        facts=ConversationFacts.from_dict(svc.chats.load_facts(chat_id)),
        notifications=svc.claims.pending_notifications(user["user_id"]),
    )


def finish_turn(ctx: AppContext, user_text: str, reply: str) -> None:
    """Koniec UDANEJ tury: zapis faktów, kopia tekstów do FTS i tytuł, oznaczenie doręczonych powiadomień."""
    svc = ctx.svc
    svc.chats.save_facts(ctx.chat_id, ctx.facts.to_dict())
    svc.chats.record_turn(ctx.chat_id, ctx.user["user_id"], user_text, reply)
    # Powiadomienia zostały pokazane klientowi w tej turze (zdarzenie notification / pole odpowiedzi API),
    # niezależnie od tego, czy model też o nich wspomniał.
    svc.claims.mark_delivered([n["id"] for n in ctx.notifications])
