#!/usr/bin/env python3

from dataclasses import dataclass

from rbac import Actor
from services.container import Services


@dataclass
class CkRequestContext:
    """Kontekst żądania ChatKit: drugi argument server.process(), trafia do każdej metody Store i hooka serwera.

    Budowany wyłącznie z sesji logowania (cookie), nigdy z danych od klienta ChatKit.
    """

    user: dict  # profil: konto + preferencje
    actor: Actor
    svc: Services


class CkChats:
    """Adapter ChatService: wyszukiwanie rozmów idzie do wątków ChatKit (ck_items_fts), reszta do oryginału.

    Dzięki temu istniejące narzędzia search_my_chats / search_chats działają w wersji ChatKit bez zmian.
    """

    def __init__(self, base, store) -> None:
        self._base, self._store = base, store

    def search(self, actor, query, user_id=None, exclude_chat_id=None, limit=5, offset=0):
        return self._store.search(
            actor, query, user_id=user_id, exclude_thread_id=exclude_chat_id, limit=limit, offset=offset
        )

    def __getattr__(self, name):
        return getattr(self._base, name)


def ck_services(svc: Services, store) -> Services:
    """Kopia kontenera usług z wyszukiwaniem rozmów podmienionym na magazyn ChatKit."""
    from dataclasses import replace

    return replace(svc, chats=CkChats(svc.chats, store))
