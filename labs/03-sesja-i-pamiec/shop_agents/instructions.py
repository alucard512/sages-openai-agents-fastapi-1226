#!/usr/bin/env python3

from agents import RunContextWrapper

from shop_agents.context import AppContext

LANG = {"pl": "po polsku", "en": "po angielsku (in English)"}
TONE = {
    "formalny": "formalnym tonem, zwracaj się do klienta per Pan/Pani",
    "swobodny": "swobodnym, przyjaznym tonem",
}
VERBOSITY = {
    "krótko": "Odpowiadaj krótko i konkretnie.",
    "szczegółowo": "Odpowiadaj szczegółowo, z wyjaśnieniem kroków.",
}
ROLE_NAMES = {"customer": "klient sklepu", "employee": "pracownik obsługi sklepu"}


def instructions(base: str, extra: str = ""):
    """Dynamiczne instrukcje: treść agenta + użytkownik, preferencje, fakty rozmowy i powiadomienia z AppContext.

    SDK woła tę funkcję przy każdym wywołaniu modelu, więc zmiana preferencji (update_preferences)
    działa już od następnego kroku w tej samej turze.
    """

    def build(ctx: RunContextWrapper[AppContext], agent) -> str:
        app = ctx.context
        user = app.user
        parts = [
            base,
            f"Rozmówca: {user['name']} ({ROLE_NAMES.get(user['role'], user['role'])}).",
            f"Preferencje rozmówcy - odpowiadaj {LANG[user['lang']]}, {TONE[user['tone']]}. {VERBOSITY[user['verbosity']]}\n"
            f"Preferowany kanał kontaktu o statusach: {user['notify_channel']}. "
            "Gdy rozmówca prosi o zmianę języka, tonu, długości odpowiedzi lub kanału, użyj narzędzia update_preferences.",
        ]
        facts = app.facts.describe()
        if facts:
            parts.append(f"Fakty z tej rozmowy (nie dopytuj o nie ponownie):\n{facts}")
        parts.append(
            "Gdy rozmówca poda numer zamówienia, numer zgłoszenia lub opis problemu, zapamiętaj to narzędziami remember_*."
        )
        if app.notifications:
            lines = "\n".join(f"- {n['text']}" for n in app.notifications)
            parts.append(
                "Nowe informacje o zgłoszeniach rozmówcy - przekaż je w tej odpowiedzi "
                f"(wspomnij o preferowanym kanale kontaktu):\n{lines}"
            )
        if extra:
            parts.append(extra)
        return "\n\n".join(parts)

    return build
