#!/usr/bin/env python3

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Cookie, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from deps import (
    SESSION_COOKIE, ActorDep, AgentDep, ConfuzillaDep, CurrentUser, ReviewerDep, SvcDep, get_confuzilla, get_reviewer,
    get_services,
)
from rbac import PermissionDenied
from schemas import (
    Chat, ChatDetail, ChatRequest, ChatResponse, Claim, ClaimDetail, ConfuzillaToggle, DecisionRequest, ErrorResponse,
    LoginRequest, Me, PreferencesPatch, SearchHit, UserListItem,
)
from services.chats import ChatNotFound
from services.claims import ClaimError
from services.container import Services
from shop_agents.history import to_ui_items
from shop_agents.turn import finish_turn, prepare_context, session_for

load_dotenv()

CHAT_TIMEOUT_SECONDS = 60
PUBLIC_DIR = Path(__file__).parent / "public"
CLAIM_HTTP = {"not_found": 404, "conflict": 409, "invalid": 422}


async def review_in_background(svc: Services, reviewer, claim_ids: list[str]) -> None:
    """Zadanie w tle: auto-review zgłoszeń z tej tury (D15). Błędy zostają w zdarzeniach zgłoszenia."""
    from shop_agents.review import run_auto_review

    for claim_id in claim_ids:
        await run_auto_review(svc.claims, svc.orders, claim_id, reviewer)


def create_app() -> FastAPI:
    """Fabryka aplikacji. Trasy zależą wyłącznie od providerów z deps.py (Depends),
    więc w testach wystarczy app.dependency_overrides - bez monkeypatchingu i globalnego stanu."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Po restarcie dokończ review zgłoszeń, które utknęły w received / auto_review (sekcja 18 planu).
        from shop_agents.review import resume_unfinished

        svc = app.dependency_overrides.get(get_services, get_services)()
        reviewer = app.dependency_overrides.get(get_reviewer, get_reviewer)()
        task = asyncio.create_task(resume_unfinished(svc.claims, svc.orders, reviewer))
        # Menedżer sesji Streamable HTTP serwera MCP musi działać w lifespanie aplikacji hosta (shop_mcp/).
        async with app.state.mcp.session_manager.run():
            yield
        task.cancel()
        await app.dependency_overrides.get(get_confuzilla, get_confuzilla)().stop()  # proces Node Confuzilli

    app = FastAPI(title="Asystent sklepu - sesja i pamięć", lifespan=lifespan)
    chat_locks: dict[str, asyncio.Lock] = {}  # jedna tura naraz na czat (podwójne kliknięcie, F5 w trakcie)

    # --- błędy domenowe -> HTTP ---
    @app.exception_handler(ClaimError)
    async def claim_error(request: Request, exc: ClaimError) -> JSONResponse:
        return JSONResponse(status_code=CLAIM_HTTP.get(exc.code, 400), content={"detail": str(exc)})

    @app.exception_handler(PermissionDenied)
    async def permission_denied(request: Request, exc: PermissionDenied) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(ChatNotFound)
    async def chat_not_found(request: Request, exc: ChatNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Nie znaleziono czatu."})

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        print(f"Błąd w {request.method} {request.url.path}: {exc!r}")
        return JSONResponse(status_code=500, content={"detail": "Wewnętrzny błąd serwera."})

    # --- logowanie ---
    @app.get("/api/users", response_model=list[UserListItem], tags=["auth"])
    async def list_users(svc: SvcDep) -> list[dict]:
        """Lista kont do wyboru na stronie logowania (publiczna, tylko do celów szkoleniowych)."""
        return svc.users.list_users()

    @app.post("/login", response_model=UserListItem, responses={401: {"model": ErrorResponse}}, tags=["auth"])
    async def login(request: LoginRequest, response: Response, svc: SvcDep) -> dict:
        """Fałszywe logowanie: bez hasła, wystarczy wybrać użytkownika. Sesja zapisana w SQLite + ciasteczko."""
        user = svc.users.get_user(request.user_id)
        if user is None:
            raise HTTPException(status_code=401, detail="Nieznany użytkownik.")
        response.set_cookie(SESSION_COOKIE, svc.auth.create(user["user_id"]), httponly=True, samesite="lax")
        return user

    @app.post("/logout", status_code=204, tags=["auth"])
    async def logout(
        response: Response, svc: SvcDep,
        auth_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
    ) -> None:
        svc.auth.delete(auth_session)
        response.delete_cookie(SESSION_COOKIE)

    @app.get("/", include_in_schema=False)
    async def index() -> RedirectResponse:
        return RedirectResponse("/login.html")

    @app.get("/api/me", response_model=Me, tags=["users"])
    async def get_me(user: CurrentUser, actor: ActorDep) -> dict:
        return {**user, "permissions": sorted(actor.perms)}

    @app.patch("/api/me/preferences", response_model=Me, tags=["users"])
    async def patch_preferences(patch: PreferencesPatch, user: CurrentUser, actor: ActorDep, svc: SvcDep) -> dict:
        """Zmiana preferencji - ten sam walidator co tool update_preferences."""
        actor.require("prefs:write_own")
        svc.prefs.update(user["user_id"], **patch.model_dump())
        return {**svc.users.get_user(user["user_id"]), "permissions": sorted(actor.perms)}

    # --- czaty ---
    @app.get("/api/chats", response_model=list[Chat], tags=["chats"])
    async def list_chats(
        user: CurrentUser, actor: ActorDep, svc: SvcDep,
        limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
    ) -> list[dict]:
        actor.require("chats:read_own")
        return svc.chats.list_chats(user["user_id"], limit, offset)

    @app.post("/api/chats", response_model=Chat, status_code=201, tags=["chats"])
    async def create_chat(user: CurrentUser, actor: ActorDep, svc: SvcDep) -> dict:
        actor.require("chats:read_own")
        return svc.chats.create(user["user_id"])

    @app.get("/api/chats/{chat_id}", response_model=ChatDetail, responses={404: {"model": ErrorResponse}}, tags=["chats"])
    async def get_chat(chat_id: str, user: CurrentUser, actor: ActorDep, svc: SvcDep) -> dict:
        """F5: odtwarza czat z bazy - wiadomości i wywołania narzędzi z SQLiteSession (D17) + fakty."""
        actor.require("chats:read_own")
        chat = svc.chats.get(chat_id, user["user_id"])  # własność czatu; obcy = 404
        items = await session_for(svc, user["user_id"], chat_id).get_items()
        return {**chat, "items": to_ui_items(items), "facts": svc.chats.load_facts(chat_id)}

    @app.get("/api/chats/{chat_id}/facts", tags=["chats"])
    async def get_facts(chat_id: str, user: CurrentUser, svc: SvcDep) -> dict:
        svc.chats.get(chat_id, user["user_id"])
        return svc.chats.load_facts(chat_id)

    @app.post(
        "/api/chats/{chat_id}/messages", response_model=ChatResponse,
        responses={504: {"model": ErrorResponse}}, tags=["chats"],
    )
    async def send_message(
        chat_id: str, request: ChatRequest, user: CurrentUser, svc: SvcDep, agent: AgentDep,
        reviewer: ReviewerDep, background: BackgroundTasks,
    ) -> ChatResponse:
        """Jedna tura bez streamingu. Historię trzyma SQLiteSession, więc wysyłamy tylko nową wiadomość."""
        svc.chats.get(chat_id, user["user_id"])
        async with chat_locks.setdefault(chat_id, asyncio.Lock()):
            ctx = prepare_context(svc, user, chat_id)
            try:
                reply = await asyncio.wait_for(agent.run(ctx, request.message), timeout=CHAT_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                raise HTTPException(status_code=504, detail="Agent nie odpowiedział na czas.")
            finish_turn(ctx, request.message, reply)
        if ctx.new_claims:
            background.add_task(review_in_background, svc, reviewer, list(ctx.new_claims))
        return ChatResponse(
            reply=reply, chat_id=chat_id, facts=ctx.facts.to_dict(), tool_calls=ctx.calls,
            notifications=[n["text"] for n in ctx.notifications],
        )

    @app.post("/api/chats/{chat_id}/stream", tags=["chats"])
    async def stream_message(
        chat_id: str, request: ChatRequest, user: CurrentUser, svc: SvcDep, agent: AgentDep, reviewer: ReviewerDep,
    ) -> StreamingResponse:
        """Tura ze streamingiem SSE: delta | tool_called | tool_output | handoff | done | error."""
        svc.chats.get(chat_id, user["user_id"])
        ctx = prepare_context(svc, user, chat_id)

        def sse(payload: dict) -> str:
            return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

        async def events():
            async with chat_locks.setdefault(chat_id, asyncio.Lock()):
                # Powiadomienia o zgłoszeniach idą do klienta deterministycznie, zanim model zacznie odpowiadać.
                for note in ctx.notifications:
                    yield sse({"type": "notification", "text": note["text"], "claim_id": note["claim_id"]})
                try:
                    async with asyncio.timeout(CHAT_TIMEOUT_SECONDS):
                        async for event in agent.stream(ctx, request.message):
                            if event["type"] == "final":
                                finish_turn(ctx, request.message, event["text"])
                                yield sse({
                                    "type": "done", "reply": event["text"],
                                    "facts": ctx.facts.to_dict(), "tool_calls": ctx.calls,
                                })
                            else:
                                yield sse(event)
                except TimeoutError:
                    yield sse({"type": "error", "detail": "Agent nie odpowiedział na czas."})
                except Exception as exc:  # noqa: BLE001 - błąd w strumieniu zgłaszamy zdarzeniem, bez szczegółów
                    print(f"Błąd streamu {chat_id}: {exc!r}")
                    yield sse({"type": "error", "detail": "Wewnętrzny błąd serwera."})

        async def after() -> None:
            await review_in_background(svc, reviewer, list(ctx.new_claims))

        return StreamingResponse(events(), media_type="text/event-stream", background=BackgroundTask(after))

    # --- Confuzilla (serwer MCP z zadaniami i dokumentacją) w czacie pracownika ---
    @app.get("/api/confuzilla", tags=["confuzilla"])
    async def confuzilla_status(actor: ActorDep, hub: ConfuzillaDep) -> dict:
        actor.require("confuzilla:use")
        return hub.status()

    @app.put(
        "/api/chats/{chat_id}/confuzilla", tags=["confuzilla"],
        responses={503: {"model": ErrorResponse}},
    )
    async def toggle_confuzilla(
        chat_id: str, body: ConfuzillaToggle, user: CurrentUser, actor: ActorDep, svc: SvcDep, hub: ConfuzillaDep,
    ) -> dict:
        """Przełącznik per czat: włączenie startuje proces Confuzilli (jeśli jeszcze nie działa) i zapisuje fakt czatu."""
        from shop_agents.confuzilla import ConfuzillaUnavailable

        actor.require("confuzilla:use")
        svc.chats.get(chat_id, user["user_id"])
        if body.enabled:
            try:
                await hub.ensure_started()
            except ConfuzillaUnavailable as exc:
                raise HTTPException(status_code=503, detail=f"Confuzilla niedostępna: {exc}")
        async with chat_locks.setdefault(chat_id, asyncio.Lock()):  # nie w trakcie tury (finish_turn zapisuje fakty)
            svc.chats.set_fact(chat_id, "confuzilla", body.enabled)
        return {"enabled": body.enabled, **hub.status()}

    # --- reklamacje ---
    @app.get("/api/claims", response_model=list[Claim], tags=["claims"])
    async def list_claims(
        actor: ActorDep, svc: SvcDep, status: str | None = None, user_id: int | None = None,
        limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
    ) -> list[dict]:
        """Klient: własne zgłoszenia. Pracownik: wszystkie, z filtrami status / user_id / limit / offset."""
        return svc.claims.list_claims(actor, status, user_id, limit, offset)

    @app.get("/api/claims/{claim_id}", response_model=ClaimDetail, tags=["claims"])
    async def get_claim(claim_id: str, actor: ActorDep, svc: SvcDep) -> dict:
        return svc.claims.get_claim(claim_id, actor)

    @app.post("/api/claims/{claim_id}/take", response_model=Claim, tags=["claims"])
    async def take_claim(claim_id: str, actor: ActorDep, svc: SvcDep) -> dict:
        return svc.claims.take(claim_id, actor)

    @app.post("/api/claims/{claim_id}/decision", response_model=Claim, tags=["claims"])
    async def decide_claim(claim_id: str, body: DecisionRequest, actor: ActorDep, svc: SvcDep) -> dict:
        return svc.claims.decide(claim_id, actor, body.decision, body.reason)

    # --- wyszukiwanie ---
    @app.get("/api/search/chats", response_model=list[SearchHit], tags=["search"])
    async def search_chats(
        q: str, actor: ActorDep, svc: SvcDep, user_id: int | None = None,
        limit: int = Query(5, ge=1, le=20), offset: int = Query(0, ge=0),
    ) -> list[dict]:
        """FTS po rozmowach. Klient: własne; pracownik (chats:read_all): wszystkie lub wskazanego klienta."""
        return svc.chats.search(actor, q, user_id=user_id, limit=limit, offset=offset)

    # Wersja ChatKit obok /api/*: jeden endpoint POST /ck/chatkit (chatkit_app/).
    from chatkit_app.router import build_router as build_chatkit_router

    app.include_router(build_chatkit_router())

    # Serwer MCP (shop_mcp/): /mcp, tokeny osobiste, /api/mcp/*; trasy w korzeniu muszą być przed StaticFiles.
    from shop_mcp.router import setup_mcp

    setup_mcp(app)

    # Strony statyczne (login.html, chat.html, staff.html + js/) montujemy na końcu - "/" łapie wszystko,
    # co nie pasuje do tras powyżej (/docs i /openapi.json zostają dostępne). Chronione jest API, nie HTML.
    app.mount("/", StaticFiles(directory=PUBLIC_DIR, html=True), name="public")

    return app


app = create_app()
