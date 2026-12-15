#!/usr/bin/env python3

import json

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ResourceNotFoundError

from rbac import PermissionDenied
from services.claims import ClaimError
from shop_mcp.identity import ShopContext
from shop_mcp.rules import RESOURCE_RULES, allowed


def _json(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def register_resources(mcp: MCPServer, shop: ShopContext) -> None:
    """Resources (@shop://... w Claude Code). Lista i treść zależą od roli; serwisy i tak egzekwują RBAC."""

    def actor_for(uri: str):
        actor = shop.actor()
        if not allowed(RESOURCE_RULES.get(uri), actor):
            raise ResourceError(f"Brak uprawnień do zasobu {uri}.")
        return actor

    @mcp.resource("shop://rules", mime_type="application/json", description="Zasady sklepu (zwroty, reklamacje, dostawa)")
    def rules() -> str:
        actor_for("shop://rules")
        return _json(shop.svc.faq.all())

    @mcp.resource("shop://me", mime_type="application/json", description="Profil i preferencje zalogowanego użytkownika")
    def me() -> str:
        actor_for("shop://me")
        user = shop.user()
        return _json({**user, "permissions": sorted(shop.actor().perms)})

    @mcp.resource("shop://me/orders", mime_type="application/json", description="Zamówienia klienta")
    def my_orders() -> str:
        actor = actor_for("shop://me/orders")
        return _json(shop.svc.orders.get_user_orders(actor))

    @mcp.resource(
        "shop://claims/{claim_id}", mime_type="application/json", description="Zgłoszenie z historią zdarzeń"
    )
    def claim(claim_id: str) -> str:
        actor = actor_for("shop://claims/{claim_id}")
        try:
            return _json(shop.svc.claims.get_claim(claim_id, actor))
        except ClaimError as exc:  # cudze zgłoszenie klienta wygląda jak nieistniejące
            raise ResourceNotFoundError(str(exc)) from exc
        except PermissionDenied as exc:
            raise ResourceError(str(exc)) from exc

    @mcp.resource("shop://staff/queue", mime_type="application/json", description="Kolejka zgłoszeń czekających na pracownika")
    def queue() -> str:
        actor = actor_for("shop://staff/queue")
        return _json(shop.svc.claims.list_claims(actor, "awaiting_human_review"))
