# Plan: Dependency Injection / IoC w `fastapi_order_tracking`

## Context

Dziś moduły są sztywno powiązane przez importy i globalny stan:

- `app.py` importuje `run_agent` i funkcje z `services` oraz trzyma globalne `auth_sessions` i `histories`.
- `tools.py` importuje `services` bezpośrednio (nie da się podmienić danych bez monkeypatchingu).
- `agent.py` czyta `os.environ["OPENAI_MODEL"]` w środku `build_agent` i woła prawdziwy `Runner` (test = prawdziwe API OpenAI).
- `services.py` to globalne słowniki `USERS/ORDERS/TRACKING` + wolne funkcje.

Cel: odwrócić zależności (IoC), żeby każdy moduł (agent, api, services, tools, session) dało się
testować osobno z podmienionymi zależnościami - bez sieci, bez `OPENAI_API_KEY`, bez globalnego stanu.
Mechanizm: `Depends` + `app.dependency_overrides` po stronie FastAPI, a po stronie narzędzi agenta
(które NIE są częścią FastAPI) - wstrzykiwanie przez `context` Agents SDK.

Uwaga: nie udało się sprawdzić dokumentacji FastAPI przez Context7 (przekroczony limit) - użyte API
(`Depends`, `Annotated`, `dependency_overrides`, `TestClient`) jest standardowe; zweryfikujemy testami.

## Docelowa struktura (`labs/01-fastapi/fastapi_order_tracking/`)

| Plik | Rola | Zależności (wstrzykiwane) |
|---|---|---|
| `services.py` | klasy `UserRepository`, `OrderService` (logika własności zamówień/przesyłek); dane seed jako stałe domyślne | dane przez konstruktor |
| `session.py` (nowy) | `AuthSessionStore` (token -> user_id), `HistoryStore` ((user_id, session_id) -> historia) | brak (czyste klasy) |
| `tools.py` | narzędzia agenta; `UserContext` dostaje pole `orders: OrderService` | `ctx.context.orders` zamiast importu `services` |
| `agent.py` | `AgentRunner(model, ...)` z metodą `run(user, history, orders)` + `Protocol ChatAgent` | model i serwisy przez konstruktor/argumenty |
| `deps.py` (nowy) | providery `Depends`: `get_order_service`, `get_user_repo`, `get_auth_sessions`, `get_histories`, `get_agent_runner`, `get_current_user` + aliasy `Annotated[...]` | składa graf zależności |
| `app.py` | trasy używają tylko aliasów z `deps.py`; `create_app()` + `app = create_app()` (zostaje `"app:app"` dla `main.py`) | - |
| `schemas.py`, `main.py` | bez zmian | - |

### Kluczowe decyzje

1. **Singletony przez `@lru_cache` na providerach** (`get_order_service`, `get_auth_sessions`, `get_histories`, `get_agent_runner`). Stan procesu zostaje jak dziś, ale nie jest już globalną zmienną w `app.py`. Testy zawsze nadpisują providery świeżymi instancjami, więc cache nie przecieka między testami.
2. **Konfiguracja na granicy**: `os.environ["OPENAI_MODEL"]` czytane tylko w `get_agent_runner()`. Nadpisany provider => testy nie wymagają zmiennej środowiskowej ani klucza API.
3. **Narzędzia agenta** nie mogą używać `Depends` - DI idzie przez `UserContext` (`user_id`, `email`, `orders`). `AgentRunner.run` buduje kontekst z wstrzykniętego `OrderService`. Model nadal nie widzi kontekstu.
4. **Timeout/`asyncio.wait_for`** zostaje w trasie `/chat`; `ChatAgent` (Protocol) pozwala w testach podstawić fake (np. wolny agent => 504, wyjątek => 500).
5. **`get_current_user`** zależy od `AuthSessionStore` i `UserRepository` przez `Depends` (podmiana = test tras bez logowania, albo pełny test loginu z ciasteczkiem w `TestClient`).
6. Komentarze/stringi po polsku, shebang `#!/usr/bin/env python3` w każdym nowym `.py` (konwencja AGENTS.md); `load_dotenv()` zostaje tam, gdzie czytana jest konfiguracja (`deps.py`/`main.py`).

## Testy (nowe)

Dodać `pytest` do `requirements.txt` (`httpx` dla `TestClient` jest już w `fastapi[standard]`).
`labs/01-fastapi/fastapi_order_tracking/pytest.ini` z `pythonpath = .` (moduły importowane płasko).

`tests/`:
- `conftest.py` - fixture `client` budujący `create_app()` i nadpisujący `dependency_overrides` fake'ami: `OrderService` na małych danych testowych, świeże `AuthSessionStore`/`HistoryStore`, `FakeAgentRunner` (zwraca zadaną odpowiedź i dopisuje do historii).
- `test_services.py` - własność zamówień/przesyłek (cudze = "nie znaleziono"), bez FastAPI.
- `test_tools.py` - narzędzia wywołane z fałszywym `UserContext(orders=FakeOrderService)`; weryfikuje, że idą przez `ctx.context.orders` (sposób wywołania `FunctionTool.on_invoke_tool` do potwierdzenia przy implementacji).
- `test_session.py` - `AuthSessionStore`, `HistoryStore` (izolacja po `user_id` - znajomość cudzego `session_id` nic nie daje).
- `test_api.py` - 401 bez ciasteczka, login/logout, `/api/orders*`, `/api/tracking/*`, `/chat` (nowy `session_id`, kontynuacja historii, brak zapisu historii po timeoucie -> 504) z `FakeAgentRunner`.
- `test_agent.py` - `build_agent` (instrukcje zawierają imię użytkownika, wszystkie narzędzia podpięte) bez wywołania modelu.

## Kolejność prac

1. `session.py` (przeniesienie `auth_sessions`/`histories` do klas).
2. `services.py` -> klasy; `tools.py` -> `ctx.context.orders`.
3. `agent.py` -> `AgentRunner`.
4. `deps.py` + refaktor `app.py` (`create_app()`, tylko `Depends`).
5. `pytest.ini`, `requirements.txt`, `tests/`.

## Weryfikacja

- `cd labs/01-fastapi/fastapi_order_tracking && ../../../.venv/Scripts/python -m pytest -q` - wszystkie testy zielone, bez `.env` i bez sieci.
- Smoke test serwera: `python main.py` -> `/docs` się ładuje, `/login` + `/api/orders` działają, `/chat` odpowiada z prawdziwym agentem (wymaga `.env`).
- Zachowanie HTTP bez zmian (te same ścieżki, kody 401/404/504/500, ten sam `response_model`).
- Zgodnie z AGENTS.md po implementacji zapytać użytkownika (AskUserQuestion), czy uruchomić/zweryfikować kod i czy zrobić commit (z `git add docs/ai-sessions/`); nie czytać nic z `docs/ai-sessions/`.
