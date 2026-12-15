#!/usr/bin/env python3

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from datetime import datetime
from functools import partial

from agents import RunConfig, RunHooks, Runner
from chatkit.agents import AgentContext, ThreadItemConverter, stream_agent_response
from chatkit.server import ChatKitServer
from chatkit.store import NotFoundError
from chatkit.actions import Action
from chatkit.types import (
    CustomTask, ThreadItemDoneEvent, ThreadMetadata, ThreadStreamEvent, UserMessageItem, WidgetItem,
)

from chatkit_app import widgets
from chatkit_app.actions import ACTION_HANDLERS, USER_ERRORS, show
from chatkit_app.context import CkRequestContext
from chatkit_app.store import SqliteStore
from chatkit_app.tools import CLIENT_EXTRAS, STAFF_EXTRAS
from shop_agents.agents import make_triage
from shop_agents.context import AppContext, ConversationFacts
from shop_agents.review import run_auto_review
from shop_agents.runner import staff_agent

HISTORY_ITEMS = 20  # ile ostatnich elementów wątku trafia do modelu (odpowiednik SessionSettings(limit=20))
TITLE_MAX = 60
MAX_TURNS = 12

CONFUZILLA_TOOL_ID = "confuzilla"  # id narzędzia w composerze (public/ck-staff.html)
HANDOFF_LABELS = {"orders": "zamówienia", "claims": "reklamacje i zwroty", "faq": "zasady sklepu"}
TOOL_LABELS = {
    "get_user_orders": "Sprawdzam zamówienia", "get_order": "Sprawdzam zamówienie", "get_tracking": "Sprawdzam przesyłkę",
    "create_claim": "Rejestruję zgłoszenie", "get_user_claims": "Sprawdzam zgłoszenia", "get_claim_status": "Sprawdzam zgłoszenie",
    "check_policy_rules": "Sprawdzam zasady sklepu", "update_preferences": "Zapisuję preferencje",
    "search_my_chats": "Przeszukuję wcześniejsze rozmowy", "search_chats": "Przeszukuję rozmowy klientów",
    "list_claims_queue": "Pobieram kolejkę zgłoszeń", "get_claim": "Pobieram zgłoszenie", "take_claim": "Przejmuję zgłoszenie",
    "decide_claim": "Zapisuję decyzję", "get_customer_orders": "Sprawdzam zamówienia klienta",
    "search_issues": "Szukam zadań w Confuzilli", "get_issue": "Pobieram zadanie z Confuzilli",
    "search_pages": "Szukam dokumentacji w Confuzilli", "get_page": "Pobieram dokument z Confuzilli",
    "set_issue_status": "Zmieniam status zadania w Confuzilli", "add_issue_comment": "Dodaję komentarz w Confuzilli",
}  # remember_* i show_* pomijamy: zapamiętywanie jest ciche, a widget jest sam w sobie widoczny


class ShopConverter(ThreadItemConverter):
    """Elementy wątku -> wejście modelu. Widgety zastępujemy ich krótkim opisem (copy_text), workflow pomijamy."""

    async def widget_to_input(self, item: WidgetItem):
        return {
            "type": "message", "role": "user",
            "content": [{"type": "input_text", "text": f"[Pokazano rozmówcy widget: {item.copy_text or 'widget'}]"}],
        }

    async def workflow_to_input(self, item):
        return None


CONVERTER = ShopConverter()


class WorkflowHooks(RunHooks[AppContext]):
    """Handoffy i wywołania narzędzi jako zadania workflow (ChatKit sam ich nie renderuje - D-C8)."""

    async def on_handoff(self, context, from_agent, to_agent) -> None:
        label = HANDOFF_LABELS.get(to_agent.name, to_agent.name)
        await context.context.ck.add_workflow_task(
            CustomTask(title=f"Przekazuję rozmowę: {label}", icon="agent", status_indicator="complete")
        )

    async def on_tool_start(self, context, agent, tool) -> None:
        label = TOOL_LABELS.get(tool.name)
        if label:
            await context.context.ck.add_workflow_task(
                CustomTask(title=label, content=f"agent: {agent.name}", icon="bolt", status_indicator="complete")
            )


AgentStream = Callable[[AppContext, list], AsyncIterator[ThreadStreamEvent]]


async def run_agent_stream(app: AppContext, agent_input: list, confuzilla=None) -> AsyncIterator[ThreadStreamEvent]:
    """Domyślny przebieg tury: agent z Agents SDK -> zdarzenia ChatKit. W testach podmieniany.

    confuzilla: połączenie z serwerem MCP Confuzilla (pracownik z włączonym narzędziem w composerze)."""
    agent = await staff_agent(app, confuzilla, STAFF_EXTRAS) if app.actor.role == "employee" else make_triage(CLIENT_EXTRAS)
    result = Runner.run_streamed(
        agent, agent_input, context=app, hooks=WorkflowHooks(),
        run_config=RunConfig(workflow_name="Shop ChatKit"), max_turns=MAX_TURNS,
    )
    async for event in stream_agent_response(app.ck, result):
        yield event


def keep_complete_turns(items: list) -> list:
    """Okno historii zaczynamy od wiadomości użytkownika (jak keep_complete_turns w wersji z SQLiteSession)."""
    for index, item in enumerate(items):
        if item.type == "user_message":
            return items[index:]
    return items


class ShopChatKitServer(ChatKitServer[CkRequestContext]):
    def __init__(self, store: SqliteStore, reviewer, agent_stream: AgentStream | None = None, confuzilla=None) -> None:
        super().__init__(store)
        self.reviewer = reviewer
        self.agent_stream = agent_stream or partial(run_agent_stream, confuzilla=confuzilla)
        self._tasks: set[asyncio.Task] = set()  # referencje do zadań w tle (auto-review)

    # --- tura rozmowy ---
    async def respond(
        self, thread: ThreadMetadata, input_user_message: UserMessageItem | None, context: CkRequestContext
    ) -> AsyncIterator[ThreadStreamEvent]:
        app = AppContext(
            user=dict(context.user), actor=context.actor, chat_id=thread.id, svc=context.svc,
            facts=ConversationFacts.from_dict(thread.metadata.get("facts", {})),  # fakty żyją w metadanych wątku
        )
        app.ck = AgentContext(thread=thread, store=self.store, request_context=context)
        if input_user_message is not None and context.actor.can("confuzilla:use"):
            # Confuzilla = narzędzie w composerze (persistent): wybór dotyczy tej wiadomości i zostaje w faktach wątku.
            choice = input_user_message.inference_options.tool_choice
            app.facts.confuzilla = bool(choice and choice.id == CONFUZILLA_TOOL_ID)

        # Powiadomienia o zgłoszeniach: deterministycznie jako widgety, zanim model zacznie odpowiadać.
        for item in self.pending_notification_items(thread, context):
            yield ThreadItemDoneEvent(item=item)

        if input_user_message is not None and not thread.title:
            text = " ".join(c.text for c in input_user_message.content if getattr(c, "text", None)).strip()
            thread.title = text if len(text) <= TITLE_MAX else text[: TITLE_MAX - 1] + "…"

        page = await self.store.load_thread_items(thread.id, None, HISTORY_ITEMS, "desc", context)
        agent_input = await CONVERTER.to_agent_input(keep_complete_turns(list(reversed(page.data))))

        async for event in self.agent_stream(app, agent_input):
            yield event

        thread.metadata = {**thread.metadata, "facts": app.facts.to_dict()}
        self.schedule_review(context, app.new_claims)

    # --- akcje widgetów ---
    async def action(
        self, thread: ThreadMetadata, action: Action, sender: WidgetItem | None, context: CkRequestContext
    ) -> AsyncIterator[ThreadStreamEvent]:
        handler = ACTION_HANDLERS.get(action.type)
        payload = action.payload if isinstance(action.payload, dict) else {}
        if handler is None:
            text = f"Nieznana akcja: {action.type}"
            async for event in show(self, thread, widgets.error_card(text), text):
                yield event
            return
        try:
            async for event in handler(self, thread, payload, sender, context):
                yield event
        except USER_ERRORS as exc:  # np. brak uprawnień, zgłoszenie przejęte przez kogoś innego
            async for event in show(self, thread, widgets.error_card(str(exc)), str(exc)):
                yield event

    # --- powiadomienia o zmianie statusu zgłoszenia ---
    def pending_notification_items(self, thread: ThreadMetadata, context: CkRequestContext) -> list[WidgetItem]:
        """Niedoręczone powiadomienia klienta -> elementy widgetów (oznacza je jako doręczone)."""
        svc = context.svc
        notes = svc.claims.pending_notifications(context.actor.user_id)
        items = [
            WidgetItem(
                id=self.store.generate_item_id("message", thread, context), thread_id=thread.id,
                created_at=datetime.now(), widget=widgets.notification_card(n["text"], n["claim_id"]), copy_text=n["text"],
            )
            for n in notes
        ]
        svc.claims.mark_delivered([n["id"] for n in notes])
        return items

    async def process(self, request, context: CkRequestContext):
        """Odświeżenie wątku przez klienta (fetchUpdates) dociąga powiadomienia dopisane poza turą rozmowy."""
        try:
            data = json.loads(request)
        except ValueError:
            data = {}
        if data.get("type") == "threads.get_by_id":
            thread_id = (data.get("params") or {}).get("thread_id", "")
            try:
                thread = await self.store.load_thread(thread_id, context)
            except NotFoundError:
                thread = None
            if thread is not None:
                for item in self.pending_notification_items(thread, context):
                    await self.store.add_thread_item(thread.id, item, context)
        return await super().process(request, context)

    # --- auto-review w tle ---
    def schedule_review(self, context: CkRequestContext, claim_ids: list[str]) -> None:
        for claim_id in claim_ids:
            task = asyncio.create_task(run_auto_review(context.svc.claims, context.svc.orders, claim_id, self.reviewer))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
