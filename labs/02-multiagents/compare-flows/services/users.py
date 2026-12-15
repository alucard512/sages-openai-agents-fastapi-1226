#!/usr/bin/env python3

import copy

from services.fixtures import USERS


class UserService:
    """Konta użytkowników. Dane przez konstruktor (domyślnie kopia przykładowych)."""

    def __init__(self, users: dict[int, dict] | None = None) -> None:
        self._users = copy.deepcopy(USERS) if users is None else users

    def get_user(self, user_id: int) -> dict | None:
        return self._users.get(user_id)
