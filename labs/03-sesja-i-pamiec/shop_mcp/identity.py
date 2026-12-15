#!/usr/bin/env python3

import asyncio
import inspect
from collections.abc import Callable
from dataclasses import dataclass, field

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError

from rbac import Actor, PermissionDenied
from services.chats import ChatNotFound
from services.claims import ClaimError
from services.container import Services
from shop_mcp.audit import AuditService
from shop_mcp.rules import TOOL_RULES, allowed
from shop_mcp.tokens import TokenService

DOMAIN_ERRORS = (ClaimError, PermissionDenied, ValueError, ChatNotFound)


# Ścieżka endpointu MCP (konwencja Claude Code). Odpowiedzi na tej ścieżce psuje pośrednik na loopbacku
# na niektórych maszynach, co omija middleware ChunkedForMcpClients (PROGRESS-MCP.md, D15-D17).
MCP_PATH = "/mcp"


@dataclass
class ShopContext:
    """Wspólny stan serwera MCP: usługi (rozwiązywane leniwie, żeby testy mogły je podmienić), tożsamość, audyt.

    Tożsamość pochodzi WYŁĄCZNIE z tokenu: w HTTP z nagłówka Authorization (middleware SDK -> get_access_token),
    w stdio z tokenu w zmiennej SHOP_MCP_TOKEN (sprawdzanego przy każdym wywołaniu). Argumenty narzędzi
    nigdy nie wpływają na tożsamość.
    """

    get_svc: Callable[[], Services]
    get_reviewer: Callable[[], object]
    public_url: str = "http://localhost:9000"
    stdio_token: str | None = None
    agents: object | None = None  # AgentGateway (agent_tool.py); domyślnie tworzony przy pierwszym użyciu
    _tasks: set = field(default_factory=set)

    @property
    def svc(self) -> Services:
        return self.get_svc()

    @property
    def tokens(self) -> TokenService:
        return TokenService(self.svc.db)

    @property
    def audit(self) -> AuditService:
        return AuditService(self.svc.db)

    @property
    def resource_url(self) -> str:
        return f"{self.public_url}{MCP_PATH}"

    # --- tożsamość ---
    def user(self) -> dict:
        access = get_access_token()
        if access is not None and access.subject:
            user_id = int(access.subject)
        elif self.stdio_token is not None:
            row = self.tokens.verify(self.stdio_token)
            if row is None:
                raise PermissionDenied("Token SHOP_MCP_TOKEN wygasł lub został unieważniony.")
            user_id = row["user_id"]
        else:
            raise PermissionDenied("Brak uwierzytelnienia.")
        user = self.svc.users.get_user(user_id)
        if user is None:
            raise PermissionDenied("Nieznany użytkownik.")
        return user

    def actor(self) -> Actor:
        user = self.user()
        return Actor(user_id=user["user_id"], role=user["role"])

    def can_see(self, rules: dict, name: str) -> bool:
        """Czy bieżący użytkownik widzi element (narzędzie, resource, prompt); bez tożsamości - nic."""
        try:
            return allowed(rules.get(name), self.actor())
        except PermissionDenied:
            return False

    # --- wykonanie narzędzia ---
    async def run(self, tool: str, fn: Callable):
        """Wspólne wykonanie narzędzia: tożsamość -> kontrola uprawnienia -> fn(actor, user) -> audyt.

        Błędy domenowe (RBAC, reguły zgłoszeń, nieznany zasób) wracają do klienta jako isError z komunikatem.
        """
        try:
            user = self.user()
        except PermissionDenied as exc:  # brak/wygasły token: bez audytu (nie wiadomo, kto pyta)
            raise ToolError(str(exc)) from exc
        actor = Actor(user_id=user["user_id"], role=user["role"])
        ok = False
        try:
            if not allowed(TOOL_RULES.get(tool), actor):
                raise PermissionDenied(f"Brak uprawnień do narzędzia {tool}.")
            result = fn(actor, user)
            if inspect.isawaitable(result):
                result = await result
            if isinstance(result, dict) and set(result) == {"error"}:  # serwisy zwracają {"error": ...} dla braku zasobu
                raise ToolError(result["error"])
            ok = True
            return result
        except DOMAIN_ERRORS as exc:
            raise ToolError(str(exc)) from exc
        finally:
            self.audit.record(user["user_id"], tool, ok)

    # --- auto-review zgłoszeń w tle (jak ShopChatKitServer.schedule_review) ---
    def schedule_review(self, claim_ids: list[str]) -> None:
        from shop_agents.review import run_auto_review

        svc, reviewer = self.svc, self.get_reviewer()
        for claim_id in claim_ids:
            task = asyncio.create_task(run_auto_review(svc.claims, svc.orders, claim_id, reviewer))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
