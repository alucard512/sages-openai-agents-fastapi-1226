#!/usr/bin/env python3

import asyncio
import json  # noqa: F401 - używane po odkomentowaniu logów na końcu /chat
import os
import uuid
from pathlib import Path

from agents import Agent, Runner
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from services import USERS
from tools import TOOLS, UserContext

load_dotenv()

CHAT_TIMEOUT_SECONDS = 30
INDEX_HTML = Path(__file__).parent / "index.html"

# Aktualnie zalogowany użytkownik - na stałe ten sam dla każdej rozmowy.
# W prawdziwym systemie pochodziłby z uwierzytelnionej sesji lub tokena.
CURRENT_USER = USERS[1]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    # Brak session_id oznacza nową rozmowę - serwer wygeneruje identyfikator.
    session_id: str | None = Field(default=None, max_length=64)


class ChatResponse(BaseModel):
    reply: str
    session_id: str


def build_agent(user: dict) -> Agent[UserContext]:
    return Agent[UserContext](
        name="Support",
        model=os.environ["OPENAI_MODEL"],
        instructions=f"""
        Pomagaj klientom sklepu.

        Do sprawdzania statusu zamówienia i przesyłki używaj dostępnych narzędzi.
        Nie zgaduj - jeśli narzędzie zwróci błąd, poinformuj o tym klienta.

        Nie zgaduj ani nie wymyślaj kodów, numerów i identyfikatorów (np. tracking_id), których nie
        dostałeś w instrukcji ani jako wynik narzędzia. Jeśli potrzebujesz takiej wartości, najpierw
        wywołaj narzędzie, które ją zwraca, poczekaj na jego wynik i dopiero wtedy użyj jej w kolejnym wywołaniu.

        Aktualny użytkownik (klient, z którym rozmawiasz):
        - imię i nazwisko: {user["name"]}

        Dostęp do cudzych danych blokują same narzędzia - jeśli zwrócą błąd, poinformuj o tym klienta.
        """,
        tools=TOOLS,
    )


app = FastAPI(title="Order tracking")
agent = build_agent(CURRENT_USER)

# Lokalna historia rozmów w pamięci procesu API: session_id -> lista elementów wejścia.
# Znika po restarcie serwera i nie jest współdzielona między procesami (np. workerami).
histories: dict[str, list] = {}


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Nieobsłużone błędy zwracamy jako JSON, bez ujawniania szczegółów klientowi.
    print(f"Błąd w {request.method} {request.url.path}: {exc!r}")
    return JSONResponse(status_code=500, content={"detail": "Wewnętrzny błąd serwera."})


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(INDEX_HTML)


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    session_id = request.session_id or uuid.uuid4().hex
    history = histories.get(session_id, [])
    history = [*history, {"role": "user", "content": request.message}]

    try:
        result = await asyncio.wait_for(
            Runner.run(
                agent,
                history,
                # Model nie widzi kontekstu - tylko narzędzia.
                context=UserContext(
                    user_id=CURRENT_USER["user_id"],
                    email=CURRENT_USER["email"],
                ),
            ),
            timeout=CHAT_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="Agent nie odpowiedział na czas.")

    # Odkomentuj, aby zobaczyć logi całej rozmowy (wejście, wywołania narzędzi, odpowiedzi):
    # print("\n--- Elementy rozmowy ---")
    # print(json.dumps(result.to_input_list(), indent=2, ensure_ascii=False))

    # Zapisz historię dopiero po udanej odpowiedzi (przy timeoucie tura nie trafia do historii).
    histories[session_id] = result.to_input_list()

    return ChatResponse(reply=str(result.final_output), session_id=session_id)

