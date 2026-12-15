#!/usr/bin/env python3

import asyncio
from collections.abc import AsyncIterator

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from shop_agents.context import AppContext
from shop_agents.turn import finish_turn, prepare_context
from shop_mcp.identity import ShopContext

ASK_TIMEOUT_SECONDS = 60  # jak CHAT_TIMEOUT_SECONDS w app.py
ASK = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True)
POLICY = ToolAnnotations(read_only_hint=True, open_world_hint=True)


class AgentGateway:
    """Uruchamia agentów sklepu (OpenAI Agents SDK). Importy leniwe: agenci czytają OPENAI_MODEL przy imporcie.

    W testach podstawia się fałszywą implementację o tym samym interfejsie (bez modelu i sieci).
    """

    def stream(self, app: AppContext, message: str) -> AsyncIterator[dict]:
        """Tura rozmowy: zdarzenia delta | tool_called | tool_output | handoff, na końcu final."""
        from shop_agents.runner import AgentRunner

        return AgentRunner().stream(app, message)

    async def policy(self, app: AppContext, question: str) -> str:
        """Agent FAQ jako narzędzie: odpowiada wyłącznie na podstawie search_rules."""
        from agents import Runner

        from shop_agents.agents import make_faq

        result = await Runner.run(make_faq(), question, context=app, max_turns=6)
        return str(result.final_output)


def register_agent_tools(mcp: MCPServer, shop: ShopContext) -> None:
    gateway = shop.agents or AgentGateway()

    @mcp.tool(annotations=ASK)
    async def ask_assistant(message: str, ctx: Context, conversation_id: str | None = None) -> dict:
        """Zadaje pytanie asystentowi sklepu w języku naturalnym (agent z pamięcią rozmowy).

        Klient rozmawia z agentem triage (zamówienia, reklamacje, zasady), pracownik z agentem obsługi zgłoszeń.
        Rozmowa jest zapisywana i widoczna w aplikacji webowej. Użyj conversation_id z poprzedniej odpowiedzi,
        aby kontynuować wątek. Do prostych odczytów preferuj narzędzia bezpośrednie (tańsze i szybsze).

        Args:
            message: Treść wiadomości do asystenta.
            conversation_id: Numer rozmowy z poprzedniej odpowiedzi (puste = nowa rozmowa).
        """

        async def go(actor, user):
            svc = shop.svc
            chat = svc.chats.get(conversation_id, user["user_id"]) if conversation_id else svc.chats.create(user["user_id"])
            app = prepare_context(svc, user, chat["chat_id"])
            reply, step = "", 0
            try:
                async with asyncio.timeout(ASK_TIMEOUT_SECONDS):
                    async for event in gateway.stream(app, message):
                        kind = event["type"]
                        if kind == "final":
                            reply = event["text"]
                        elif kind in ("tool_called", "handoff"):
                            step += 1
                            label = event.get("name") or f"przekazanie: {event.get('to')}"
                            try:
                                await ctx.report_progress(step, message=str(label))
                            except Exception:  # noqa: BLE001 - brak tokenu postępu u klienta nie jest błędem
                                pass
            except TimeoutError:
                raise ToolError("Asystent nie odpowiedział na czas.") from None
            finish_turn(app, message, reply)
            if app.new_claims:
                shop.schedule_review(list(app.new_claims))
            return {"reply": reply, "conversation_id": chat["chat_id"], "tool_calls": app.calls}

        return await shop.run("ask_assistant", go)

    @mcp.tool(annotations=POLICY)
    async def check_policy_rules(question: str) -> dict:
        """Odpowiada na pytanie o zasady sklepu (zwroty, reklamacje, dostawa, płatności) - agent FAQ.

        Args:
            question: Pytanie o zasady, np. "ile mam czasu na zwrot?".
        """

        async def go(actor, user):
            app = prepare_context(shop.svc, user, "mcp-policy")
            return {"answer": await gateway.policy(app, question)}

        return await shop.run("check_policy_rules", go)
