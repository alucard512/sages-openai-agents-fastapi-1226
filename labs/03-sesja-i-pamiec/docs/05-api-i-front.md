# 05. API i front

Swagger z pełnym opisem: `/docs`. Wszystkie trasy poza `/api/users`, `/login`, `/logout` wymagają cookie `auth_session`
(brak -> 401, front przekierowuje na `login.html`).

## Endpointy

| Metoda | Ścieżka | Uprawnienie / dostęp | Opis |
|---|---|---|---|
| GET | `/api/users` | publiczne | konta do wyboru na ekranie logowania |
| POST | `/login` | publiczne | `{user_id}` -> sesja w SQLite + cookie `httponly`, `samesite=lax` |
| POST | `/logout` | - | usuwa sesję i cookie |
| GET | `/api/me` | zalogowany | profil, rola, lista uprawnień, preferencje |
| PATCH | `/api/me/preferences` | `prefs:write_own` | ten sam walidator co tool `update_preferences` |
| GET | `/api/chats` | `chats:read_own` | czaty użytkownika, najnowsze pierwsze; `limit`, `offset` |
| POST | `/api/chats` | `chats:read_own` | nowy pusty czat |
| GET | `/api/chats/{id}` | właściciel | **F5**: metadane + elementy rozmowy + fakty |
| GET | `/api/chats/{id}/facts` | właściciel | same fakty |
| POST | `/api/chats/{id}/messages` | właściciel | tura bez streamingu (JSON) |
| POST | `/api/chats/{id}/stream` | właściciel | tura ze streamingiem **SSE** |
| GET | `/api/claims` | wg roli | klient: własne; pracownik: wszystkie; filtry `status`, `user_id`, `limit`, `offset` |
| GET | `/api/claims/{id}` | wg roli | szczegóły + zdarzenia |
| POST | `/api/claims/{id}/take` | `claims:review` | przejęcie zgłoszenia |
| POST | `/api/claims/{id}/decision` | `claims:review` | `{decision: accept\|reject, reason}` |
| GET | `/api/search/chats` | `chats:read_own` / `chats:read_all` | `q`, `user_id` (tylko pracownik), `limit`, `offset` |
| GET | `/`, `/login.html`, `/chat.html`, `/staff.html`, `/js/*` | statyczne | front |

Statyki montowane są **na końcu** (`app.mount("/")`), więc nie przesłaniają tras API ani `/docs`.

## Odtwarzanie czatu po F5

Stan czatu nie jest w przeglądarce, tylko w bazie. Identyfikator bieżącego czatu siedzi w URL (`chat.html#<chat_id>`).

```mermaid
sequenceDiagram
    participant B as Przeglądarka
    participant A as FastAPI
    participant D as SQLite

    B->>B: F5 (URL: chat.html#a1b2c3)
    B->>A: GET /api/me, GET /api/chats
    A-->>B: profil, lista czatów
    B->>A: GET /api/chats/a1b2c3
    A->>D: chats (własność), SQLiteSession.get_items(), chat_state
    A-->>B: items (message, tool_call, tool_output) + facts
    Note over B: bez #id front otwiera najnowszy czat z listy
```

`to_ui_items()` (`shop_agents/history.py`) zamienia elementy sesji SDK na `kind`:

| `kind` | Skąd | Wygląd |
|---|---|---|
| `message` | wiadomość user / assistant | dymek |
| `tool_call` | `function_call` (w tym `transfer_to_*` = handoff) | zwijany blok z argumentami |
| `tool_output` | `function_call_output` | zwijany blok z wynikiem |

Elementy rozumowania modelu są pomijane.

## Streaming (SSE)

`POST /api/chats/{id}/stream` zwraca `text/event-stream`; każda linia to `data: {json}`. Front czyta strumień przez
`fetch` + `ReadableStream` (EventSource nie umie POST).

| Zdarzenie `type` | Pola | Kiedy |
|---|---|---|
| `notification` | `text`, `claim_id` | na początku tury, jeśli klient ma niedoręczone zmiany statusu |
| `delta` | `text` | fragment odpowiedzi modelu |
| `tool_called` | `name`, `arguments` | model wywołał narzędzie |
| `tool_output` | `output` | wynik narzędzia |
| `handoff` | `from`, `to` | przekazanie rozmowy do specjalisty |
| `done` | `reply`, `facts`, `tool_calls` | koniec udanej tury (po zapisie stanu) |
| `error` | `detail` | timeout (60 s) lub błąd; bez szczegółów wewnętrznych |

Agent `faq` jest narzędziem, więc jego tokeny nie pojawiają się jako `delta`. Po `done` front odświeża listę czatów
(tytuł), `/api/me` (preferencje) i `/api/claims`.

## Front (bez bundlera)

Statyczne strony HTML, **Preact + htm + `@preact/signals`** z `esm.sh` (import map, wersje przypięte), Tailwind z CDN.
Wymaga internetu przy pierwszym załadowaniu.

```mermaid
flowchart TB
    subgraph Strony
        LH[login.html] --> LA[js/login-app.js]
        CH[chat.html] --> CA[js/chat-app.js]
        SH[staff.html] --> SA[js/staff-app.js]
    end
    subgraph Wspólne[moduły współdzielone]
        CMP[components.js<br/>Header, ChatList, ChatPane,<br/>SidePanel, Notification]
        ST[store.js<br/>signals + akcje]
        API[api.js<br/>fetch, 401, SSE]
        LB[labels.js<br/>etykiety stanów, preferencje]
    end
    LA --> API
    CA --> CMP
    SA --> CMP
    CA --> ST
    SA --> ST
    CMP --> ST
    CMP --> LB
    ST --> API
```

| Strona | Co robi |
|---|---|
| `login.html` | lista kont z `/api/users`, po wyborze `POST /login`; pracownik -> `staff.html`, klient -> `chat.html` |
| `chat.html` | lista czatów, rozmowa ze streamingiem, zwijane narzędzia, 🔔 powiadomienia; panel: preferencje, fakty, "Moje zgłoszenia" (odświeżane co 5 s) |
| `staff.html` | kolejka zgłoszeń (filtr stanu, stronicowanie, odświeżanie co 5 s), szczegóły z rekomendacją i zdarzeniami, przejmij / akceptuj / odrzuć, obok czat z agentem `staff` |

Stan frontu to `signal`-e w `store.js` (`me`, `chats`, `chatId`, `items`, `facts`, `streamingText`, `busy`, `error`,
`claims`); komponenty czytają `.value` i same się przerysowują.

## Wersja terminalowa

`run_chat.py` robi to samo co trasa `/stream`, bez HTTP: `prepare_context` -> `AgentRunner.run` -> `finish_turn`,
a auto-review uruchamia od razu (w serwerze to zadanie w tle). Na końcu ma zakomentowany blok wypisujący elementy
sesji (logi całej rozmowy), zgodnie z konwencją repo.
