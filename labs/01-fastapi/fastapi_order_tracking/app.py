#!/usr/bin/env python3

import asyncio
import secrets
import uuid
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from agent import run_agent
from schemas import (
    ChatRequest,
    ChatResponse,
    ErrorResponse,
    LoginRequest,
    Order,
    Tracking,
    User,
)
from services import USERS, get_order_data, get_tracking_data, get_user_orders_data

load_dotenv()

CHAT_TIMEOUT_SECONDS = 30
PUBLIC_DIR = Path(__file__).parent / "public"

SESSION_COOKIE = "auth_session"

# Sesje logowania w pamięci procesu: token z ciasteczka -> user_id.
# Znikają po restarcie serwera (wtedy trzeba zalogować się ponownie).
auth_sessions: dict[str, int] = {}


def get_current_user(
    auth_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> dict:
    # Użytkownika ustalamy wyłącznie po tokenie sesji z ciasteczka (nie po danych od klienta).
    user_id = auth_sessions.get(auth_session) if auth_session else None
    if user_id is None:
        raise HTTPException(status_code=401, detail="Zaloguj się, aby kontynuować.")
    return USERS[user_id]


CurrentUser = Annotated[dict, Depends(get_current_user)]


app = FastAPI(title="Order tracking")

# Lokalna historia rozmów w pamięci procesu API: (user_id, session_id) -> lista elementów wejścia.
# Klucz zawiera user_id, więc znajomość cudzego session_id nie daje dostępu do cudzej rozmowy.
# Znika po restarcie serwera i nie jest współdzielona między procesami (np. workerami).
histories: dict[tuple[int, str], list] = {}


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Nieobsłużone błędy zwracamy jako JSON, bez ujawniania szczegółów klientowi.
    print(f"Błąd w {request.method} {request.url.path}: {exc!r}")
    return JSONResponse(status_code=500, content={"detail": "Wewnętrzny błąd serwera."})


@app.get("/api/users", response_model=list[User], tags=["auth"])
async def list_users() -> list[dict]:
    """Lista kont do wyboru na stronie logowania (publiczna, tylko do celów szkoleniowych)."""
    return list(USERS.values())


@app.post(
    "/login",
    response_model=User,
    responses={401: {"model": ErrorResponse}},
    tags=["auth"],
)
async def login(request: LoginRequest, response: Response) -> dict:
    """Fałszywe logowanie: bez hasła, wystarczy wybrać użytkownika. Ustawia ciasteczko sesji."""
    user = USERS.get(request.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Nieznany użytkownik.")
    token = secrets.token_urlsafe(32)
    auth_sessions[token] = user["user_id"]
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
    return user


@app.post("/logout", status_code=204, tags=["auth"])
async def logout(
    response: Response,
    auth_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> None:
    """Usuwa sesję z serwera i ciasteczko z przeglądarki."""
    if auth_session:
        auth_sessions.pop(auth_session, None)
    response.delete_cookie(SESSION_COOKIE)


@app.get("/", include_in_schema=False)
async def index() -> RedirectResponse:
    return RedirectResponse("/chat.html")


@app.get("/api/me", response_model=User, tags=["users"])
async def get_me(user: CurrentUser) -> dict:
    """Zwraca aktualnie zalogowanego użytkownika."""
    return user


@app.get("/api/orders", response_model=list[Order], tags=["orders"])
async def list_orders(user: CurrentUser) -> list[dict]:
    """Zwraca listę wszystkich zamówień aktualnego użytkownika."""
    return get_user_orders_data(user["user_id"])


@app.get(
    "/api/orders/{order_id}",
    response_model=Order,
    responses={404: {"model": ErrorResponse}},
    tags=["orders"],
)
async def get_order(order_id: int, user: CurrentUser) -> dict:
    """Zwraca status zamówienia aktualnego użytkownika."""
    data = get_order_data(order_id, user["user_id"])
    if "error" in data:
        raise HTTPException(status_code=404, detail=data["error"])
    return data


@app.get(
    "/api/tracking/{tracking_id}",
    response_model=Tracking,
    responses={404: {"model": ErrorResponse}},
    tags=["tracking"],
)
async def get_tracking(tracking_id: str, user: CurrentUser) -> dict:
    """Zwraca informacje o przesyłce z zamówienia aktualnego użytkownika."""
    data = get_tracking_data(tracking_id, user["user_id"])
    if "error" in data:
        raise HTTPException(status_code=404, detail=data["error"])
    return data


@app.post(
    "/chat",
    response_model=ChatResponse,
    responses={504: {"model": ErrorResponse}},
    tags=["chat"],
)
async def chat(request: ChatRequest, user: CurrentUser) -> ChatResponse:
    session_id = request.session_id or uuid.uuid4().hex
    history_key = (user["user_id"], session_id)
    history = [*histories.get(history_key, []), {"role": "user", "content": request.message}]

    try:
        reply, new_history = await asyncio.wait_for(
            run_agent(user, history),
            timeout=CHAT_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="Agent nie odpowiedział na czas.")

    # Zapisz historię dopiero po udanej odpowiedzi (przy timeoucie tura nie trafia do historii).
    histories[history_key] = new_history

    return ChatResponse(reply=reply, session_id=session_id)


# Pliki statyczne (chat.html, orders.html, login.html) montujemy na końcu - "/" łapie wszystko,
# co nie pasuje do powyższych tras (m.in. /docs i /openapi.json zostają dostępne).
# Strony są statyczne; chronione są endpointy API - strona po 401 przekierowuje na login.html.
app.mount("/", StaticFiles(directory=PUBLIC_DIR, html=True), name="public")
