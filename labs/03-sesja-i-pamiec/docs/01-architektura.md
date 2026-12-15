# 01. Architektura

## Zasady projektowe

| Zasada | Jak jest zrealizowana |
|---|---|
| Tożsamość tylko z sesji logowania | `Actor` budowany z cookie; ani klient, ani model nie podają `user_id` |
| Jedno miejsce dostępu do danych | wszystko przez `services/`; trasy REST i narzędzia agentów wołają te same metody |
| Uprawnienia na dwóch poziomach | `is_enabled` ukrywa narzędzie przed modelem, serwis i tak odrzuca naruszenie |
| Stan trwały, proces bezstanowy | czaty, fakty, reklamacje, preferencje i sesje logowania w SQLite; restart nic nie gubi |
| Testowalność bez modelu | agent, reviewer i usługi podmieniane przez `app.dependency_overrides` |
| Jeden punkt zmiany stanu reklamacji | `ClaimService.transition()`, patrz [04-reklamacje.md](04-reklamacje.md) |

## Warstwy i zależności

Strzałka oznacza "importuje / woła". Zależności idą tylko w dół.

```mermaid
flowchart TB
    FE[public/ - HTML + JS]
    API[app.py - trasy<br/>deps.py - Depends, CurrentUser, ActorDep]
    SA[shop_agents/<br/>turn, runner, agents, tools, instructions, review, history]
    SV[services/<br/>container, chats, claims, prefs, users, orders, faq, auth]
    CORE[rbac.py - Actor, uprawnienia<br/>db.py - Database]
    DB[(SQLite)]

    FE --> API
    API --> SA
    API --> SV
    SA --> SV
    SV --> CORE
    CORE --> DB
```

Composition root: `services/container.py` buduje komplet serwisów (`Services`), a `deps.py` udostępnia go trasom
(`get_services` z `lru_cache`, czyli singleton na proces). `run_chat.py` składa to samo ręcznie.

## Komponenty

| Komponent | Plik | Rola |
|---|---|---|
| `Database` | `db.py` | krótkie połączenie na operację, WAL, `init()` tworzy schemat i seed |
| `Services` | `services/container.py` | paczka: `prefs`, `users`, `orders`, `faq`, `claims`, `chats`, `auth` |
| `AppContext` | `shop_agents/context.py` | kontekst jednej tury: użytkownik, `Actor`, `chat_id`, serwisy, fakty, powiadomienia |
| `AgentRunner` | `shop_agents/runner.py` | uruchamia agenta z sesją SQLite; wariant zwykły i strumieniowy |
| `prepare_context` / `finish_turn` | `shop_agents/turn.py` | początek i koniec tury (wczytanie i zapis stanu) |
| `run_auto_review` | `shop_agents/review.py` | krok grafu reklamacji uruchamiany w tle |
| `create_app()` | `app.py` | fabryka aplikacji, obsługa błędów, lifespan, montowanie statyków |

## Cykl życia jednej tury czatu

```mermaid
sequenceDiagram
    participant B as Przeglądarka
    participant A as FastAPI (app.py)
    participant T as turn.py
    participant R as AgentRunner
    participant S as SQLiteSession
    participant M as Model (OpenAI)
    participant D as SQLite

    B->>A: POST /api/chats/{id}/stream {message}
    A->>D: auth_sessions -> user, prawo do czatu
    A->>T: prepare_context
    T->>D: fakty czatu, niedoręczone powiadomienia
    A-->>B: SSE notification (jeśli są)
    A->>R: stream(ctx, message)
    R->>S: wczytaj historię (limit 20, pełne tury)
    loop pętla agenta
        R->>M: instrukcje dynamiczne + historia + narzędzia
        M-->>R: tekst lub wywołanie narzędzia / handoff
        R->>D: narzędzia -> serwisy (claims, prefs, chats...)
        R-->>B: SSE delta / tool_called / handoff
    end
    R->>S: zapisz nowe elementy sesji
    A->>T: finish_turn
    T->>D: fakty, messages + FTS, tytuł, powiadomienia doręczone
    A-->>B: SSE done {reply, facts}
    A->>A: zadanie w tle: auto-review nowych zgłoszeń
```

Szczegóły kolejności w `finish_turn`: zapis faktów, kopia tekstów user/assistant do `messages` + FTS5, tytuł czatu
(przy pierwszej turze), `delivered_at` dla powiadomień pokazanych w tej turze. Tura **nieudana** (timeout, błąd modelu)
nie zapisuje niczego z tej listy.

Jedna tura naraz na czat: `asyncio.Lock` per `chat_id` w `app.py` (podwójne kliknięcie, F5 w trakcie odpowiedzi).

## Procesy w tle i start serwera

```mermaid
flowchart LR
    T[tura klienta tworzy zgłoszenie<br/>create_claim -> ctx.new_claims] --> BG[BackgroundTask<br/>review_in_background]
    BG --> RA[run_auto_review]
    RA --> DB[(claims + claim_events)]
    ST[start serwera - lifespan] --> RU[resume_unfinished]
    RU -->|zgłoszenia w received / auto_review| RA
```

- Auto-review jest zadaniem w tle **po** odpowiedzi do klienta, więc czat nie czeka na ocenę.
- Błąd w auto-review nie gubi zgłoszenia: zostaje w stanie `auto_review` z wpisem o błędzie, a przy następnym starcie
  serwera `lifespan` dokańcza zaległe zgłoszenia.

## Obsługa błędów

| Źródło | Wyjątek | HTTP | W narzędziu agenta |
|---|---|---|---|
| brak uprawnienia | `PermissionDenied` | 403 | `{"error": "..."}` |
| zgłoszenie nie istnieje / cudze | `ClaimError("not_found")` | 404 | `{"error": "..."}` |
| niedozwolone przejście, cudze przypisanie, duplikat | `ClaimError("conflict")` | 409 | `{"error": "..."}` |
| zła decyzja, brak powodu, zły termin | `ClaimError("invalid")` | 422 | `{"error": "..."}` |
| cudzy lub nieistniejący czat | `ChatNotFound` | 404 | - |
| timeout tury | `asyncio.TimeoutError` | 504 (JSON) / zdarzenie `error` (SSE) | - |
| inny wyjątek | `Exception` | 500 bez szczegółów | - |

Narzędzie zwraca błąd jako dane (`{"error": ...}`), więc model może go wyjaśnić użytkownikowi i nie przerywa tury.
