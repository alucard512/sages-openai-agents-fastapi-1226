# Handoff: architektura `fastapi_order_tracking` (DI / IoC)

Dokument dla agenta, który nie widzi historii rozmowy. Stan na 2026-12-15. Ścieżki są względne
wobec korzenia repo; kod aplikacji leży w `labs/01-fastapi/fastapi_order_tracking/` (dalej: `APP/`).

## 1. Co to jest

Szkoleniowa aplikacja (kurs Sages): sklepowy agent wsparcia zbudowany na **OpenAI Agents SDK**
(`openai-agents`) i **FastAPI**. Użytkownik loguje się (fałszywe logowanie, bez hasła), pyta czatem
o zamówienia i przesyłki, a agent odpowiada, wołając narzędzia. Dane to słowniki w pamięci procesu.
Komentarze, prompty i teksty użytkownika są **po polsku** i tak ma zostać.

Cel obecnej architektury: **odwrócenie zależności (IoC)**, żeby każdy moduł dało się testować osobno
z podmienionymi zależnościami, bez sieci, bez `OPENAI_API_KEY` i bez globalnego stanu.

## 2. Mapa modułów (`APP/`)

| Plik | Odpowiedzialność | Od czego zależy |
|---|---|---|
| `services.py` | `UserRepository`, `OrderService` (logika + kontrola własności zamówień/przesyłek). Stałe `USERS/ORDERS/TRACKING` to tylko domyślne dane seed. | dane przez konstruktor (domyślnie seed) |
| `session.py` | `AuthSessionStore` (token cookie -> user_id), `HistoryStore` ((user_id, session_id) -> historia rozmowy). Czyste klasy w pamięci procesu. | nic |
| `tools.py` | Narzędzia agenta `get_order`, `get_user_orders`, `get_tracking` (`@function_tool`), lista `TOOLS`, dataclass `UserContext(email, user_id, orders)`. | `ctx.context.orders` (nie importują serwisów) |
| `agent.py` | `Protocol ChatAgent` (`async run(user, history) -> (reply, new_history)`), `build_agent(user, model)`, `AgentRunner(model, orders)`. | model i `OrderService` z konstruktora |
| `tracing.py` | `ModelCallLogger` (`TracingProcessor`) wypisuje `[model-call] user_id=… model=… tokens(in/out)=… czas`; `setup_tracing()`. | SDK |
| `deps.py` | **Composition root**: providery `Depends`, aliasy `Annotated`, `get_current_user`. | wszystko powyżej |
| `app.py` | `create_app()` + `app = create_app()`. Trasy zależą tylko od aliasów z `deps.py`. | `deps.py`, `schemas.py`, `tracing.py` |
| `schemas.py` | Modele Pydantic (`ChatRequest/Response`, `User`, `Order`, `Tracking`, `LoginRequest`, `ErrorResponse`). | - |
| `main.py` | Tylko uruchamia uvicorn (`"app:app"`, port **9000**, reload, wyklucza `main.py` z reloadu). | - |
| `public/` | Statyczny front: `login.html`, `chat.html`, `orders.html`, `common.js`. Montowany na `/` na końcu `create_app()`. | - |
| `deps.md` | Diagram Mermaid grafu zależności (patrz uwaga w pkt 8). | - |

Importy są **płaskie** (`from services import ...`), bo katalog `APP/` jest korzeniem importów
(uruchamianie z tego katalogu; `pytest.ini` ma `pythonpath = .`).

## 3. Graf zależności (`deps.py`)

```
get_current_user -> get_auth_sessions, get_user_repo (+ cookie "auth_session")
get_agent_runner -> get_order_service, get_model
get_model        -> get_openai_model (MODEL_PROVIDER=openai, domyślnie)
                 -> get_ollama_model (MODEL_PROVIDER=ollama, @lru_cache)
```

- Singletony na proces (`@lru_cache`): `get_user_repo`, `get_order_service`, `get_auth_sessions`,
  `get_histories`, `get_ollama_model`.
- **Bez cache**: `get_agent_runner` (bezstanowy, tworzony per żądanie) i `get_model`. Dzięki temu
  podmiana `get_order_service` albo `get_model` przenosi się też na agenta.
- Aliasy używane w trasach: `UserRepoDep`, `OrderServiceDep`, `AuthSessionsDep`, `HistoriesDep`,
  `AgentDep`, `CurrentUser`.
- `os.environ[...]` jest czytane **dopiero w providerach** (`get_openai_model`, `get_ollama_model`),
  więc po podmianie providera testy nie potrzebują `OPENAI_MODEL` ani klucza API.

## 4. Jak działa DI dla narzędzi agenta (ważne)

Narzędzia Agents SDK **nie są częścią FastAPI**, więc nie mogą używać `Depends`. Zależności
wstrzykujemy przez `context` uruchomienia: `AgentRunner.run` buduje
`UserContext(user_id, email, orders=<wstrzyknięty OrderService>)` i przekazuje go do `Runner.run(...,
context=...)`. Narzędzie robi `ctx.context.orders.get_order(order_id, ctx.context.user_id)`.
Model **nie widzi** kontekstu (w schemacie narzędzia nie ma parametru `ctx`), a tożsamość użytkownika
pochodzi z sesji, nie od modelu. Wzorzec "kontrola własności w serwisie, nie w prompcie": cudze
zamówienie/przesyłka zwraca `{"error": "Nie znaleziono ..."}` identycznie jak nieistniejące.

## 5. Przepływ żądania `/chat`

1. `get_current_user` mapuje cookie `auth_session` na użytkownika (inaczej 401).
2. Trasa składa historię: `HistoryStore.get(user_id, session_id)` + nowa wiadomość użytkownika.
   Brak `session_id` w żądaniu = nowa rozmowa, serwer generuje `uuid4().hex`.
3. `asyncio.wait_for(agent.run(user, history), CHAT_TIMEOUT_SECONDS=30)`; timeout = **504**
   i historia **nie** jest zapisywana.
4. Po sukcesie `HistoryStore.save(...)`. Odpowiedź: `ChatResponse(reply, session_id)`.
5. Niezłapane wyjątki -> generyczny JSON **500** (`{"detail": "Wewnętrzny błąd serwera."}`), bez
   szczegółów dla klienta.

`AgentRunner.run` wywołuje `Runner.run(build_agent(user, model), history, context=UserContext(...),
run_config=RunConfig(workflow_name="Order support", trace_metadata={"user_id": str(user_id)}))`.
Klucz historii zawiera `user_id`, więc znajomość cudzego `session_id` nic nie daje.

## 6. Wybór modelu

- Domyślnie OpenAI: `get_openai_model()` zwraca nazwę z `OPENAI_MODEL` (SDK sam tworzy klienta
  z `OPENAI_API_KEY`).
- `MODEL_PROVIDER=ollama`: `OpenAIChatCompletionsModel` na `AsyncOpenAI(base_url=OLLAMA_BASE_URL
  lub http://localhost:11434/v1, api_key="ollama")`, model z `OLLAMA_MODEL` (domyślnie
  `bielik-4.5b-tools:latest`). Używa **Chat Completions**, bo Ollama nie obsługuje w pełni
  Responses API.
- `build_agent` i `AgentRunner` przyjmują `str | Model`.

## 7. Testy

Uruchamianie (z `APP/`, bez `.env` i bez sieci):

```
cd labs/01-fastapi/fastapi_order_tracking
../../../.venv/Scripts/python -m pytest -q      # Windows; na macOS/Linux: .venv/bin/python
```

Stan na 2026-12-15: **31 testów przechodzi**. Zależności: `pytest` jest w `requirements.txt`,
`httpx` (dla `TestClient`) przychodzi z `fastapi[standard]`. Nie ma `pytest-asyncio` - testy
async wołają kod przez `asyncio.run(...)`.

- `tests/conftest.py`: małe dane testowe (`TEST_USERS/ORDERS/TRACKING`), `FakeAgent` (zapisuje
  `calls`, ma pole `error` do symulacji awarii), fixtury `users/orders/auth_sessions/histories/agent`,
  `client` (świeże `create_app()` + `app.dependency_overrides[...]` dla 5 providerów) i `logged_in`
  (zalogowany jako user 1; cookie trzyma `TestClient`).
- `test_services.py`, `test_session.py`: czyste klasy bez FastAPI (m.in. izolacja historii per
  użytkownik, cudze = "nie znaleziono").
- `test_tools.py`: narzędzia wołane przez `tool.on_invoke_tool(ToolContext(...), json_args)` z
  `FakeOrders`; dowodzi, że idą przez `ctx.context.orders`. Wynik bywa `str` (JSON) lub obiekt,
  więc helper normalizuje.
- `test_agent.py`: `build_agent` (imię użytkownika w instrukcjach, `TOOLS` podpięte) i `AgentRunner`
  z podmienionym `agent.Runner.run` (monkeypatch). Asercja sprawdza też
  `run_config.trace_metadata == {"user_id": "1"}`.
- `test_api.py`: 401 bez logowania, login/logout, sfałszowane cookie, własność zamówień/przesyłek,
  podmiana `get_current_user`, `/chat` (nowa sesja, kontynuacja historii, izolacja między
  użytkownikami, 504 + brak zapisu historii, generyczny 500, walidacja 422).

**Receptura nowego testu:** zbuduj `create_app()`, wpisz fałszywe zależności do
`app.dependency_overrides[provider] = lambda: fake`, użyj `TestClient`. Nie podmieniaj niczego
monkeypatchem, jeśli provider istnieje. Uwaga: `client` w `conftest.py` **nie** podmienia
`get_model`; działa, bo podmieniony jest cały `get_agent_runner`. Jeśli test tworzy prawdziwy
`AgentRunner` przez `get_agent_runner`, podmień też `get_model`.

## 8. Znane niespójności i pułapki

- **`deps.md` jest nieaktualny w jednym miejscu**: diagram mówi `POST /api/chat`, a faktyczna trasa
  to **`POST /chat`** (bez `/api`). Pozostałe trasy API są pod `/api/...`; `/login`, `/logout`, `/chat`
  nie. Źródłem prawdy jest `app.py`.
- **Tracing**: `app.py` woła `setup_tracing()` w `create_app()`, które dodaje `ModelCallLogger`
  przez `add_trace_processor` (obok domyślnego eksportu do OpenAI). W `.env.example` ustawione jest
  `OPENAI_AGENTS_DISABLE_TRACING=1` i linia `set_tracing_disabled(False)` w `tracing.py` jest
  **zakomentowana**, więc przy domyślnej konfiguracji logi `[model-call]` mogą się nie pojawiać.
  Odkomentuj `set_tracing_disabled(False)`, żeby je zobaczyć; zakomentowana alternatywa
  `set_trace_processors([ModelCallLogger()])` zatrzymuje dane lokalnie (bez eksportu do OpenAI).
  `tracing.py` ma też niezsortowane importy (ostrzeżenie lintera, bez wpływu na działanie).
- `create_app()` wywołuje `setup_tracing()` przy każdym wywołaniu, więc testy dodają procesor
  wielokrotnie (nieszkodliwe, bo nie ma modelu w testach, ale warto o tym wiedzieć).
- Stan (sesje logowania, historie) jest **w pamięci procesu**: znika po restarcie i nie jest
  współdzielony między workerami. Przy `reload=True` każdy reload zeruje sesje.
- `uvicorn` nasłuchuje na porcie 9000; jeśli coś już go zajmuje, nie zabijaj cudzego procesu.
- `curl` na Windows psuje polskie znaki w body JSON (błąd "There was an error parsing the body") -
  w ręcznych testach używaj ASCII albo pliku z body.
- `asyncio.TimeoutError` w `app.py` mógłby być wbudowanym `TimeoutError` (lint UP041), kosmetyka.

## 9. Konwencje repo (z `AGENTS.md` / `CLAUDE.md`)

- Każdy skrypt: shebang `#!/usr/bin/env python3`, `load_dotenv()` zaraz po importach, konfiguracja
  z `os.environ` (np. `OPENAI_MODEL`), nigdy sekrety w kodzie. `.env` jest lokalny i gitignorowany.
  Nowe zmienne dodawaj też do `.env.example`.
- Skrypty Agents SDK kończą się **zakomentowanym** blokiem logowania całej rozmowy
  (`json.dumps(result.to_input_list(), indent=2, ensure_ascii=False)`) z polskim komentarzem; w
  `agent.py` jest on na końcu `AgentRunner.run`.
- Nie ładuj skilli Pythona (python/pip/venv) dla pracy w tym repo; używaj powłoki.
- Środowisko: `./install.sh` tworzy `.venv`; Windows `.venv/Scripts`, macOS/Linux `.venv/bin`;
  powłoka to Git Bash.
- Commity: dołączaj nieśledzone pliki z `docs/ai-sessions/` (`git add docs/ai-sessions/`), ale
  **nigdy nie czytaj** zawartości tego katalogu (służy tylko do archiwizacji).
- Po wygenerowaniu kodu labów zapytaj użytkownika (AskUserQuestion), czy uruchomić/zweryfikować kod i
  czy zrobić commit, i zrób to, co wybierze.

## 10. Jak rozszerzać

- **Nowa zależność**: dodaj klasę, provider w `deps.py` (z `@lru_cache`, jeśli ma trzymać stan),
  alias `Annotated[..., Depends(provider)]`, użyj aliasu w trasie, dodaj override do `conftest.py`.
- **Nowe narzędzie agenta**: funkcja `@function_tool` w `tools.py` z `ctx: RunContextWrapper[UserContext]`,
  logika w serwisie wołanym przez `ctx.context.<serwis>`, dopisz do `TOOLS`. Nową zależność narzędzia
  dodaj jako pole `UserContext` i przekaż ją w `AgentRunner.run`.
- **Podmiana źródła danych** (np. baza zamiast słowników): zaimplementuj te same metody co
  `OrderService`/`UserRepository` i zmień tylko provider w `deps.py`; trasy, narzędzia i testy
  tras zostają bez zmian.
- **Podmiana agenta w testach**: wystarczy obiekt z `async run(user, history) -> (reply, history)`
  (spełnia `ChatAgent`).

## 11. Szybka weryfikacja po zmianach

1. `pytest -q` w `APP/` -> wszystkie zielone, bez `.env`.
2. Smoke test: `python main.py` (z `APP/`), potem `/docs` (200), `POST /login {"user_id":1}`
   (zapisz cookie), `GET /api/orders`, `GET /api/orders/1003` (cudze -> 404),
   `POST /chat {"message": "..."}` (wymaga `.env` z `OPENAI_API_KEY` i `OPENAI_MODEL`, albo
   `MODEL_PROVIDER=ollama` i działającej Ollamy).
3. Zatrzymaj tylko serwer, który sam uruchomiłeś.
