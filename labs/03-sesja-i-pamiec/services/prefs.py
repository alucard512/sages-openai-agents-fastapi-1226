#!/usr/bin/env python3

from db import Database
from services.fixtures import DEFAULT_PREFS

# Dozwolone wartości - ten sam słownik waliduje tool update_preferences i REST PATCH.
PREF_CHOICES: dict[str, tuple[str, ...]] = {
    "lang": ("pl", "en"),
    "tone": ("formalny", "swobodny"),
    "verbosity": ("krótko", "szczegółowo"),
    "notify_channel": ("email", "sms", "brak"),
}


class PrefsService:
    """Preferencje użytkownika w SQLite (brakujące pola -> wartości domyślne)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, user_id: int) -> dict:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM user_prefs WHERE user_id = ?", (user_id,)).fetchone()
        prefs = dict(DEFAULT_PREFS)
        if row:
            prefs.update({k: row[k] for k in PREF_CHOICES if row[k]})
        return prefs

    def update(self, user_id: int, **changes: str | None) -> dict:
        """Zmienia tylko podane (nie-None) pola. Zły klucz lub wartość -> ValueError."""
        changes = {k: v for k, v in changes.items() if v is not None}
        for key, value in changes.items():
            if key not in PREF_CHOICES:
                raise ValueError(f"Nieznana preferencja: {key}")
            if value not in PREF_CHOICES[key]:
                raise ValueError(f"Niedozwolona wartość {value!r} dla {key}; dozwolone: {', '.join(PREF_CHOICES[key])}")
        merged = {**self.get(user_id), **changes}
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO user_prefs (user_id, lang, tone, verbosity, notify_channel)"
                " VALUES (:user_id, :lang, :tone, :verbosity, :notify_channel)"
                " ON CONFLICT(user_id) DO UPDATE SET lang=excluded.lang, tone=excluded.tone,"
                " verbosity=excluded.verbosity, notify_channel=excluded.notify_channel",
                {"user_id": user_id, **merged},
            )
        return merged
