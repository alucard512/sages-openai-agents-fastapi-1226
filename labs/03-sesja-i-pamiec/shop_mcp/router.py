#!/usr/bin/env python3

import html
import sys
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Cookie, FastAPI, Form, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from mcp.server.auth.provider import construct_redirect_uri
from pydantic import BaseModel, Field

from deps import SESSION_COOKIE, CurrentUser, SvcDep, get_reviewer, get_services
from rbac import ROLE_PERMISSIONS
from shop_mcp.identity import ShopContext
from shop_mcp.oauth import ShopAuthProvider, csrf_token
from shop_mcp.server import ChunkedForMcpClients, ShopMCPServer, build_mcp_server, http_routes, public_url
from shop_mcp.tokens import PAT, TokenService

STDIO_SCRIPT = Path(__file__).resolve().parent.parent / "mcp_stdio.py"


class TokenCreate(BaseModel):
    name: str = Field("", max_length=60, description="Nazwa tokenu (np. laptop)")


def connect_commands(shop: ShopContext, token: str | None = None) -> dict:
    """Gotowe polecenia `claude mcp add` (dla tokenu osobistego albo logowania OAuth)."""
    commands = {"oauth": f"claude mcp add --transport http shop {shop.resource_url}"}
    if token:
        commands["http"] = (
            f'claude mcp add --transport http shop {shop.resource_url} --header "Authorization: Bearer {token}"'
        )
        commands["stdio"] = (
            f'claude mcp add --transport stdio --env SHOP_MCP_TOKEN={token} shop -- "{sys.executable}" "{STDIO_SCRIPT}"'
        )
    return commands


def build_router(shop: ShopContext) -> APIRouter:
    """Zarządzanie tokenami osobistymi (cookie sesji jak w /api/*): lista, tworzenie, unieważnianie, audyt."""
    router = APIRouter(prefix="/api/mcp", tags=["mcp"])

    @router.get("/info")
    async def info(user: CurrentUser) -> dict:
        return {"url": shop.resource_url, "commands": connect_commands(shop), "user": user["name"], "role": user["role"]}

    @router.get("/tokens")
    async def list_tokens(user: CurrentUser, svc: SvcDep) -> list[dict]:
        return TokenService(svc.db).list_for_user(user["user_id"])

    @router.post("/tokens", status_code=201)
    async def create_token(body: TokenCreate, user: CurrentUser, svc: SvcDep) -> dict:
        """Tworzy token osobisty (ważny 24 h). Wartość jawna jest zwracana tylko tutaj - potem widać sam prefiks."""
        token, info_ = TokenService(svc.db).create(user["user_id"], PAT, name=body.name.strip())
        return {"token": token, "info": info_, "commands": connect_commands(shop, token)}

    @router.delete("/tokens/{token_id}", status_code=204)
    async def revoke_token(token_id: int, user: CurrentUser, svc: SvcDep) -> None:
        if not TokenService(svc.db).revoke(user["user_id"], token_id):
            raise HTTPException(status_code=404, detail="Nie znaleziono tokenu.")

    @router.get("/audit")
    async def audit(user: CurrentUser, limit: int = Query(20, ge=1, le=200)) -> list[dict]:
        """Ostatnie wywołania narzędzi MCP przez to konto (nazwa, wynik, czas - bez argumentów)."""
        return shop.audit.recent(user["user_id"], limit)

    return router


ROLE_NAMES = {"customer": "klient", "employee": "pracownik"}
PAGE = """<!DOCTYPE html><html lang="pl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Zgoda na dostęp - Asystent sklepu</title><style>
body{{font-family:system-ui,sans-serif;background:#f1f5f9;display:flex;justify-content:center;padding:2rem}}
main{{background:#fff;border-radius:.5rem;box-shadow:0 1px 3px #0003;padding:1.5rem;max-width:30rem;width:100%}}
h1{{font-size:1.2rem;margin:0 0 .5rem}}li{{font-size:.9rem}}.muted{{color:#64748b;font-size:.85rem}}
button{{padding:.5rem 1rem;border-radius:.375rem;border:1px solid #cbd5e1;background:#fff;cursor:pointer}}
button.ok{{background:#1e293b;color:#fff;border-color:#1e293b}}form{{display:flex;gap:.5rem;margin:1rem 0}}
</style></head><body><main>{body}</main></body></html>"""


def page(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(PAGE.format(body=body), status_code=status)


def build_consent_router(shop: ShopContext, provider: ShopAuthProvider) -> APIRouter:
    """Ekran zgody OAuth: korzysta z cookie sesji sklepu (to samo logowanie co reszta aplikacji)."""
    router = APIRouter(tags=["mcp"], include_in_schema=False)

    def session_user(svc, token: str | None) -> dict | None:
        user_id = svc.auth.get_user_id(token)
        return svc.users.get_user(user_id) if user_id is not None else None

    @router.get("/mcp-consent")
    async def consent(req: str, svc: SvcDep, auth_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None):
        user = session_user(svc, auth_session)
        if user is None:  # brak sesji: logowanie i powrót na ten ekran
            return RedirectResponse(f"/login.html?next={quote('/mcp-consent?req=' + req, safe='')}", status_code=303)
        loaded = provider.load_request(req)
        if loaded is None:
            return page("<h1>Żądanie wygasło</h1><p>Wróć do Claude Code i uruchom logowanie ponownie (/mcp).</p>", 400)
        client, params = loaded
        perms = "".join(f"<li>{html.escape(p)}</li>" for p in sorted(ROLE_PERMISSIONS.get(user["role"], ())))
        return page(f"""
<h1>Zgoda na dostęp do sklepu</h1>
<p>Aplikacja <b>{html.escape(client.client_name or client.client_id)}</b> prosi o dostęp do serwera MCP sklepu
jako <b>{html.escape(user["name"])}</b> ({ROLE_NAMES.get(user["role"], user["role"])}).</p>
<p class="muted">Aplikacja uzyska uprawnienia tej roli:</p><ul>{perms}</ul>
<p class="muted">Dostęp odświeża się automatycznie, a unieważnisz go na stronie <a href="/mcp-tokens.html">tokenów MCP</a>.
Adres zwrotny: {html.escape(str(params.redirect_uri))}. Logowanie w tym labie jest szkoleniowe (bez hasła).</p>
<form method="post" action="/mcp-consent">
<input type="hidden" name="req" value="{html.escape(req)}">
<input type="hidden" name="csrf" value="{csrf_token(auth_session, req)}">
<button class="ok" name="decision" value="allow">Zezwól</button>
<button name="decision" value="deny">Odmów</button></form>
<p class="muted">To nie Ty? <a href="/login.html?next={quote('/mcp-consent?req=' + req, safe='')}">Zaloguj jako inny użytkownik</a></p>""")

    @router.post("/mcp-consent")
    async def decide(
        svc: SvcDep, req: Annotated[str, Form()], csrf: Annotated[str, Form()], decision: Annotated[str, Form()],
        auth_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
    ):
        user = session_user(svc, auth_session)
        if user is None:
            return page("<h1>Brak sesji</h1><p>Zaloguj się i spróbuj ponownie.</p>", 401)
        if csrf != csrf_token(auth_session, req):
            return page("<h1>Nieprawidłowy token formularza</h1>", 403)
        loaded = provider.load_request(req)
        if loaded is None:
            return page("<h1>Żądanie wygasło</h1><p>Uruchom logowanie w Claude Code ponownie.</p>", 400)
        _, params = loaded
        redirect = str(params.redirect_uri)
        if decision == "allow":
            code = provider.grant(req, user["user_id"])  # kod powiązany z użytkownikiem z SESJI, nie z żądania
            return RedirectResponse(construct_redirect_uri(redirect, code=code, state=params.state), status_code=303)
        provider.deny(req)
        return RedirectResponse(
            construct_redirect_uri(redirect, error="access_denied", state=params.state), status_code=303
        )

    return router


def setup_mcp(app: FastAPI) -> ShopMCPServer:
    """Wpina serwer MCP w aplikację: trasy w korzeniu (/mcp, .well-known, OAuth), API tokenów, lifespan w app.state.

    Usługi i reviewer są rozwiązywane leniwie przez app.dependency_overrides, więc testy podmieniają je jak zwykle.
    """
    shop = ShopContext(
        get_svc=lambda: app.dependency_overrides.get(get_services, get_services)(),
        get_reviewer=lambda: app.dependency_overrides.get(get_reviewer, get_reviewer)(),
        public_url=public_url(),
    )
    provider = ShopAuthProvider(shop)
    server = build_mcp_server(shop, oauth_provider=provider)  # OAuth (DCR + PKCE) obok tokenów osobistych
    app.include_router(build_router(shop))
    app.include_router(build_consent_router(shop, provider))
    app.router.routes.extend(http_routes(server))  # przed montażem StaticFiles na "/"
    app.add_middleware(ChunkedForMcpClients)
    app.state.mcp, app.state.mcp_shop = server, shop
    return server
