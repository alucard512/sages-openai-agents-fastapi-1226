#!/usr/bin/env python3

import os

from mcp.server import MCPServer
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from pydantic import AnyHttpUrl
from starlette.routing import Route

from shop_mcp.agent_tool import register_agent_tools
from shop_mcp.auth import ShopTokenVerifier
from shop_mcp.identity import MCP_PATH, ShopContext
from shop_mcp.prompts import register_prompts
from shop_mcp.resources import register_resources
from shop_mcp.rules import PROMPT_RULES, RESOURCE_RULES, TOOL_RULES
from shop_mcp.tokens import SCOPE
from shop_mcp.tools import register_tools

INSTRUCTIONS = (
    "Sklep internetowy: zamówienia, przesyłki, zgłoszenia (zwroty i reklamacje) oraz zasady sklepu. "
    "Klient widzi tylko własne dane; pracownik obsługuje kolejkę zgłoszeń. Lista narzędzi zależy od roli. "
    "Prosty odczyt rób narzędziami bezpośrednimi, a ask_assistant tylko do pytań w języku naturalnym."
)


def public_url() -> str:
    """Publiczny adres aplikacji (issuer OAuth i zasób MCP). Domyślnie lokalny serwer z main.py."""
    return os.environ.get("MCP_PUBLIC_URL", "http://localhost:9000").rstrip("/")


class ShopMCPServer(MCPServer):
    """MCPServer z listami filtrowanymi rolą zalogowanego użytkownika (jedna instancja, wielu użytkowników).

    To tylko widoczność (RBAC poziom 1); egzekwowanie uprawnień robią ShopContext.run() i serwisy.
    """

    shop: ShopContext

    async def list_tools(self):
        return [t for t in await super().list_tools() if self.shop.can_see(TOOL_RULES, t.name)]

    async def list_resources(self):
        return [r for r in await super().list_resources() if self.shop.can_see(RESOURCE_RULES, str(r.uri))]

    async def list_resource_templates(self):
        return [t for t in await super().list_resource_templates() if self.shop.can_see(RESOURCE_RULES, t.uri_template)]

    async def list_prompts(self):
        return [p for p in await super().list_prompts() if self.shop.can_see(PROMPT_RULES, p.name)]


def build_mcp_server(shop: ShopContext, *, http: bool = True, oauth_provider=None) -> ShopMCPServer:
    """Jeden serwer dla obu wariantów: http (z autoryzacją tokenami) i stdio (tożsamość z SHOP_MCP_TOKEN)."""
    options: dict = {}
    if http:
        options["auth"] = AuthSettings(
            issuer_url=AnyHttpUrl(shop.public_url),
            resource_server_url=AnyHttpUrl(shop.resource_url),
            required_scopes=[SCOPE],
            validate_token_resource=True,
            client_registration_options=(
                ClientRegistrationOptions(enabled=True, valid_scopes=[SCOPE], default_scopes=[SCOPE])
                if oauth_provider else None
            ),
            revocation_options=RevocationOptions(enabled=True) if oauth_provider else None,
        )
        if oauth_provider is not None:
            options["auth_server_provider"] = oauth_provider  # SDK wystawia /authorize, /token, /register, /revoke
        else:
            options["token_verifier"] = ShopTokenVerifier(shop)
    server = ShopMCPServer(name="shop", title="Sklep: zamówienia i reklamacje", instructions=INSTRUCTIONS, **options)
    server.shop = shop
    register_tools(server, shop)
    register_agent_tools(server, shop)
    register_resources(server, shop)
    register_prompts(server, shop)
    return server


def http_routes(server: ShopMCPServer) -> list[Route]:
    """Trasy serwera HTTP (/shop-mcp, .well-known, /authorize...) do wpięcia w korzeń aplikacji FastAPI.

    SDK zwraca osobną aplikację Starlette z middleware uwierzytelniania; przy wpinaniu samych tras middleware
    trzeba nałożyć na /shop-mcp ręcznie, inaczej żądania nie dostają tożsamości (scope["user"]).
    """
    mcp_app = server.streamable_http_app(streamable_http_path=MCP_PATH)
    routes = list(mcp_app.routes)
    for route in routes:
        if getattr(route, "path", None) == MCP_PATH:
            for cls, args, kwargs in reversed(mcp_app.user_middleware):
                route.app = cls(route.app, *args, **kwargs)
    return routes
