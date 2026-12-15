#!/usr/bin/env python3

import copy

from rbac import Actor
from services.fixtures import USERS
from services.prefs import PrefsService


class UserService:
    """Konta (fixtures) + preferencje z SQLite. Profil to jeden słownik: dane konta + lang/tone/verbosity/notify_channel."""

    def __init__(self, prefs: PrefsService, users: dict[int, dict] | None = None) -> None:
        self._users = copy.deepcopy(USERS) if users is None else users
        self._prefs = prefs

    def get_user(self, user_id: int) -> dict | None:
        user = self._users.get(user_id)
        if user is None:
            return None
        return {**user, **self._prefs.get(user_id)}

    def list_users(self) -> list[dict]:
        """Lista do ekranu logowania (publiczna, tylko szkoleniowo) - bez preferencji."""
        return [dict(u) for u in self._users.values()]

    @staticmethod
    def actor(user: dict) -> Actor:
        return Actor(user_id=user["user_id"], role=user["role"])
