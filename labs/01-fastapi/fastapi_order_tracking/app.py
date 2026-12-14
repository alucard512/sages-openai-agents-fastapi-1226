#!/usr/bin/env python3

import asyncio
import uuid
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from agent import run_agent
from schemas import ChatRequest, ChatResponse, ErrorResponse, Order, Tracking, User
from services import USERS, get_order_data, get_tracking_data, get_user_orders_data

load_dotenv()

CHAT_TIMEOUT_SECONDS = 30
PUBLIC_DIR = Path(__file__).parent / "public"

# Aktualnie zalogowany użytkownik - na stałe ten sam dla każdej rozmowy.
# W prawdziwym systemie pochodziłby z uwierzytelnionej sesji lub tokena.
CURRENT_USER = USERS[1]


def get_current_user() -> dict:
    return CURRENT_USER


CurrentUser = Annotated[dict, Depends(get_current_user)]


app = FastAPI(title="Order tracking")

# Lokalna historia rozmów w pamięci procesu API: session_id -> lista elementów wejścia.
# Znika po restarcie serwera i nie jest współdzielona między procesami (np. workerami).
histories: dict[str, list] = {}


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Nieobsłużone błędy zwracamy jako JSON, bez ujawniania szczegółów klientowi.
    print(f"Błąd w {request.method} {request.url.path}: {exc!r}")
    return JSONResponse(status_code=500, content={"detail": "Wewnętrzny błąd serwera."})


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
    history = [*histories.get(session_id, []), {"role": "user", "content": request.message}]

    try:
        reply, new_history = await asyncio.wait_for(
            run_agent(user, history),
            timeout=CHAT_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="Agent nie odpowiedział na czas.")

    # Zapisz historię dopiero po udanej odpowiedzi (przy timeoucie tura nie trafia do historii).
    histories[session_id] = new_history

    return ChatResponse(reply=reply, session_id=session_id)


# Pliki statyczne montujemy na końcu - "/" łapie wszystko, co nie pasuje do powyższych tras
# (m.in. /docs i /openapi.json zostają dostępne). html=True serwuje public/index.html pod "/".
app.mount("/", StaticFiles(directory=PUBLIC_DIR, html=True), name="public")
