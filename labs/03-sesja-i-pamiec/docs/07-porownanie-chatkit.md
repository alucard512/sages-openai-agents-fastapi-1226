# 07. Dwie wersje interfejsu: własny front vs ChatKit

Ten sam sklep, te same usługi, agenci i reguły (RBAC, maszyna stanów reklamacji) - dwa różne **transporty i interfejsy**.
Plan: [../PLAN-CHATKIT.md](../PLAN-CHATKIT.md), historia realizacji: [../PROGRESS-CHATKIT.md](../PROGRESS-CHATKIT.md).

## 1. Gdzie leży różnica

```mermaid
flowchart LR
    subgraph A[Wersja A: własne API + Preact]
        FA[chat.html / staff.html<br/>Preact + signals]
        RA["/api/* REST + SSE<br/>app.py"]
        SA[SQLiteSession<br/>agent_messages + chats/messages]
    end
    subgraph B[Wersja B: ChatKit]
        FB["ck-chat.html / ck-staff.html<br/>&lt;openai-chatkit&gt;"]
        RB["POST /ck/chatkit<br/>ShopChatKitServer"]
        SB[SqliteStore<br/>ck_threads + ck_items]
    end
    subgraph Wspolne[Wspólne]
        AG[shop_agents + instrukcje dynamiczne]
        SV[services: orders, claims, prefs, FAQ]
        DB[(data/app.db)]
    end
    FA --> RA --> SA --> DB
    FB --> RB --> SB --> DB
    RA --> AG
    RB --> AG
    AG --> SV --> DB
```

## 2. Jedna tura w obu wersjach

```mermaid
sequenceDiagram
    participant U as Użytkownik
    participant F as Front
    participant S as Serwer
    participant M as Agent (Agents SDK)
    Note over F,S: Wersja A
    U->>F: wiadomość
    F->>S: POST /api/chats/{id}/stream
    S->>M: Runner.run_streamed(session=SQLiteSession)
    M-->>S: delta, tool_called, handoff
    S-->>F: własne zdarzenia SSE
    F->>F: własny render (store.js, components.js)
    Note over F,S: Wersja B
    U->>F: wiadomość
    F->>S: POST /ck/chatkit (threads.create / add_user_message)
    S->>M: Runner.run_streamed(wejście z elementów wątku)
    M-->>S: zdarzenia Agents SDK
    S-->>F: ThreadStreamEvent (stream_agent_response)
    F->>F: render robi ChatKit (widgety, workflow)
```

## 3. Porównanie funkcji

| Funkcja | A: własne API + Preact | B: ChatKit |
|---|---|---|
| Protokół | ~12 endpointów REST + SSE (`app.py`, `schemas.py`) | **1 endpoint** `POST /ck/chatkit`, protokół z paczki |
| Lista czatów, F5, tytuły | własne trasy, `to_ui_items`, `store.js` | wbudowane (`threads.list`, `items.list`, panel historii) po stronie klienta; serwer tylko implementuje `Store` |
| Pamięć modelu | `SQLiteSession` + `keep_complete_turns` | wejście z ostatnich 20 elementów wątku (`ThreadItemConverter`) |
| Fakty z rozmowy | tabela `chat_state` | `thread.metadata["facts"]` (nie wychodzi do klienta) |
| Streaming | własne zdarzenia (`delta`, `tool_called`, ...) | `stream_agent_response` -> `ThreadStreamEvent` |
| Handoffy / narzędzia | zwijane wpisy w UI | zadania **workflow** dopisywane przez `RunHooks` (ChatKit sam handoffów nie renderuje) |
| Lista zamówień | model opisuje tekstem | widget `ListView` (klik = akcja `order.open`) |
| Zgłoszenie reklamacji | tylko rozmową (tool `create_claim`) | rozmową **albo** formularzem-widgetem (akcja `claim.create` bez LLM) |
| Preferencje | tool `update_preferences` | tool **albo** formularz (akcja `prefs.save`) |
| Kolejka i decyzja pracownika | osobny panel HTML + REST | widgety w czacie: kolejka, karta, przejęcie, formularz decyzji (akcje serwerowe) |
| Powiadomienia | SSE `notification`, znikają po F5 | widget 🔔 **zapisany w wątku**, dociągany przez `fetchUpdates()` co 5 s |
| Wyszukiwanie rozmów | FTS5 `messages_fts` | FTS5 `ck_items_fts` (adapter `CkChats`, narzędzia bez zmian) |
| Auth i RBAC | cookie + `Actor` | to samo cookie; `Actor` w `CkRequestContext`; `Store` filtruje po właścicielu |

## 4. Ile kodu trzeba napisać

| Warstwa | A (linie) | B (linie) |
|---|---|---|
| Front (HTML + JS) | ok. 680 (Preact: store, komponenty, 3 ekrany) | ok. 130 (konfiguracja `<openai-chatkit>` + 2 strony) |
| Trasy i protokół | ok. 470 (`app.py`, `schemas.py`, `runner.py`, `history.py`) | ok. 240 (`router.py`, `server.py`) |
| Magazyn danych | `SQLiteSession` z SDK + `ChatService` | ok. 210 (`store.py`: własny `Store`) |
| Widgety i akcje | - | ok. 500 (`widgets.py`, `actions.py`, `tools.py`) |

Wniosek: **ChatKit przenosi koszt z frontu na serwer.** Front prawie znika, ale trzeba zaimplementować `Store`
i zbudować widgety. Nowe możliwości (formularze, przyciski, karty) kosztują kod serwera, nie frontu.

## 5. Przepływ akcji widgetu (bez modelu)

```mermaid
sequenceDiagram
    participant K as Klient (widget)
    participant C as ChatKit (przeglądarka)
    participant S as ShopChatKitServer.action()
    participant V as ClaimService
    K->>C: wysłanie formularza (order_id, kind, reason)
    C->>S: threads.custom_action {type: claim.create, payload}
    S->>V: create_claim(actor z cookie, ...)
    V-->>S: zgłoszenie R-n (received)
    S-->>C: ThreadItemReplaced (karta zgłoszenia) + ukryty kontekst
    S->>S: schedule_review (zadanie w tle)
    Note over S,V: auto-review -> accepted / awaiting_human_review
```

Kluczowe zasady:

- payload pochodzi od klienta, więc nigdy nie niesie `user_id`; tożsamość zawsze z `Actor` z cookie,
- błędy domenowe (`ClaimError`, `PermissionDenied`) wracają jako karta błędu, nie jako wyjątek strumienia,
- po akcji do wątku trafia **ukryta notatka** (`HiddenContextItem`), żeby model znał zdarzenie przy następnej wiadomości.

## 6. Powiadomienia

```mermaid
sequenceDiagram
    participant E as Pracownik
    participant S as Serwer
    participant DB as notifications
    participant K as Klient
    E->>S: akcja claim.decide
    S->>DB: stan + zdarzenie + notification (1 transakcja)
    loop co 5 s
        K->>S: threads.get_by_id (fetchUpdates)
        S->>DB: pending_notifications(user)
        S->>S: dopisz widget 🔔 do wątku
    end
    S-->>K: wątek z nowym elementem
```

Różnice względem wersji A: powiadomienie **przeżywa F5** (jest elementem wątku) i pojawia się bez wysyłania wiadomości.
Tabela `notifications` jest wspólna - kto pierwszy odświeży (obie wersje), ten je doręcza.

## 7. Ograniczenia wersji ChatKit

- `chatkit.js` ładuje się z CDN OpenAI (wymaga internetu); `domainKey` na localhost to dowolny niepusty ciąg.
- Agent Builder (hostowane workflow) został wyłączony 2026-11-30 - używamy wyłącznie własnego serwera.
- Załączniki, dyktowanie, feedback i narzędzia klienckie świadomie pominięto (zakres z planu).
- Historie obu wersji są rozłączne (osobne tabele), preferencje, zamówienia i zgłoszenia wspólne.
- Kształt payloadu formularzy i zachowanie `fetchUpdates()` w przeglądarce wymagają weryfikacji ręcznej
  (patrz [../PROGRESS-CHATKIT.md](../PROGRESS-CHATKIT.md)).
