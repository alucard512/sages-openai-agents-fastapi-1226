#!/usr/bin/env python3

from rbac import Actor

# Widoczność i dostęp per rola: nazwa -> (wymagane uprawnienie | None, uprawnienie wykluczające | None).
# None w pierwszym polu = każdy zalogowany. Te same reguły co is_enabled w shop_agents/tools*.py (RBAC poziom 1);
# poziom 2 (serwisy) i tak odrzuca wywołanie bez uprawnień.
Rule = tuple[str | None, str | None]

TOOL_RULES: dict[str, Rule] = {
    # klient
    "get_user_orders": ("orders:read_own", None),
    "get_order": ("orders:read_own", None),
    "get_tracking": ("orders:read_own", None),
    "get_user_claims": ("claims:read_own", None),
    "get_claim_status": ("claims:read_own", None),
    "create_claim": ("claims:create_own", None),
    # wspólne
    "search_rules": (None, None),
    "update_preferences": ("prefs:write_own", None),
    "search_my_chats": ("chats:read_own", "chats:read_all"),  # pracownik używa search_chats (jak w agentach)
    "ask_assistant": (None, None),
    "check_policy_rules": (None, None),
    # pracownik
    "list_claims_queue": ("claims:read_all", None),
    "get_claim": ("claims:read_all", None),
    "take_claim": ("claims:review", None),
    "decide_claim": ("claims:review", None),
    "get_customer_orders": ("orders:read_all", None),
    "search_chats": ("chats:read_all", None),
}

RESOURCE_RULES: dict[str, Rule] = {
    "shop://rules": (None, None),
    "shop://me": (None, None),
    "shop://me/orders": ("orders:read_own", None),
    "shop://claims/{claim_id}": ("claims:read_own", None),  # pracownik ma też claims:read_all (serwis rozstrzyga)
    "shop://staff/queue": ("claims:read_all", None),
}

PROMPT_RULES: dict[str, Rule] = {
    "zglos_zwrot": ("claims:create_own", None),
    "status_zgloszen": ("claims:read_own", None),
    "przeglad_kolejki": ("claims:read_all", None),
}


def allowed(rule: Rule | None, actor: Actor) -> bool:
    if rule is None:
        return False  # nieznana nazwa = brak dostępu
    need, deny = rule
    return (need is None or actor.can(need)) and not (deny and actor.can(deny))
