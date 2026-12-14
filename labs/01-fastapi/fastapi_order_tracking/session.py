#!/usr/bin/env python3

import secrets


class AuthSessionStore:
    """Sesje logowania w pamięci procesu: token z ciasteczka -> user_id.

    Znikają po restarcie serwera (wtedy trzeba zalogować się ponownie).
    """

    def __init__(self) -> None:
        self._sessions: dict[str, int] = {}

    def create(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        self._sessions[token] = user_id
        return token

    def get_user_id(self, token: str | None) -> int | None:
        return self._sessions.get(token) if token else None

    def delete(self, token: str | None) -> None:
        if token:
            self._sessions.pop(token, None)


class HistoryStore:
    """Lokalna historia rozmów w pamięci procesu: (user_id, session_id) -> lista elementów wejścia.

    Klucz zawiera user_id, więc znajomość cudzego session_id nie daje dostępu do cudzej rozmowy.
    Znika po restarcie serwera i nie jest współdzielona między procesami (np. workerami).
    """

    def __init__(self) -> None:
        self._histories: dict[tuple[int, str], list] = {}

    def get(self, user_id: int, session_id: str) -> list:
        # Kopia - wywołujący nie zmodyfikuje przypadkiem zapisanej historii.
        return list(self._histories.get((user_id, session_id), []))

    def save(self, user_id: int, session_id: str, history: list) -> None:
        self._histories[(user_id, session_id)] = history
