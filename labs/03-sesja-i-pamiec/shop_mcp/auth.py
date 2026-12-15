#!/usr/bin/env python3

from datetime import datetime

from mcp.server.auth.provider import AccessToken, TokenVerifier

from shop_mcp.identity import ShopContext
from shop_mcp.tokens import PAT


def access_token_for(shop: ShopContext, token: str) -> AccessToken | None:
    """Token (PAT albo OAuth) -> AccessToken dla SDK; tożsamość trafia do subject (user_id jako tekst)."""
    row = shop.tokens.verify(token)
    if row is None or shop.svc.users.get_user(row["user_id"]) is None:
        return None
    return AccessToken(
        token=token,
        client_id=row["client_id"] or PAT,
        scopes=row["scopes"].split(),
        expires_at=int(datetime.fromisoformat(row["expires_at"]).timestamp()),
        resource=shop.resource_url,  # tokeny wystawiamy wyłącznie dla tego serwera (validate_token_resource)
        subject=str(row["user_id"]),
    )


class ShopTokenVerifier(TokenVerifier):
    """Weryfikacja tokenów w bazie (etap 1: tokeny osobiste). SDK woła ją przy każdym żądaniu do /shop-mcp."""

    def __init__(self, shop: ShopContext) -> None:
        self.shop = shop

    async def verify_token(self, token: str) -> AccessToken | None:
        return access_token_for(self.shop, token)
