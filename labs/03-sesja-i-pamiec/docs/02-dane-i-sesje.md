# 02. Dane i sesje

Wszystko, co trwałe, leży w **jednym pliku SQLite** (`data/app.db`, tryb WAL). Konta, zamówienia i FAQ to stałe
fixtures w pamięci (`services/fixtures.py`), tak jak w lab 02.

## Gdzie żyje który stan

| Dane | Miejsce | Trwałe? | Właściciel kodu |
|---|---|---|---|
| Konta, role | fixtures (`USERS`) | nie (kod) | `UserService` |
| Zamówienia, przesyłki, FAQ | fixtures | nie (kod) | `OrderService`, `FaqService` |
| Preferencje użytkownika | tabela `user_prefs` | tak | `PrefsService` |
| Sesje logowania | tabela `auth_sessions` | tak | `AuthService` |
| Elementy rozmowy dla modelu | tabele SDK `agent_sessions`, `agent_messages` | tak | `SQLiteSession` (SDK) |
| Lista czatów, tytuły | tabela `chats` | tak | `ChatService` |
| Teksty do wyszukiwania | `messages` + `messages_fts` (FTS5) | tak | `ChatService` |
| Fakty z rozmowy | tabela `chat_state` (JSON) | tak | `ChatService` |
| Reklamacje i ich zdarzenia | `claims`, `claim_events` | tak | `ClaimService` |
| Powiadomienia dla klienta | `notifications` | tak | `ClaimService` |

## Schemat

```mermaid
erDiagram
    CHATS ||--o{ MESSAGES : "chat_id"
    CHATS ||--o| CHAT_STATE : "chat_id"
    CHATS ||--|| AGENT_SESSIONS : "session_id = u{user_id}:{chat_id}"
    AGENT_SESSIONS ||--o{ AGENT_MESSAGES : "SDK"
    MESSAGES ||--|| MESSAGES_FTS : "rowid = id"
    CLAIMS ||--o{ CLAIM_EVENTS : "claim_id"
    CLAIMS ||--o{ NOTIFICATIONS : "claim_id"

    CHATS {
        text chat_id PK
        int user_id
        text title
        text created_at
        text updated_at
    }
    MESSAGES {
        int id PK
        text chat_id
        int user_id
        text role
        text text
    }
    CHAT_STATE {
        text chat_id PK
        text facts_json
    }
    CLAIMS {
        text claim_id PK
        int user_id
        int order_id
        text kind
        text status
        int assignee_id
        text recommendation_json
        text decision_reason
        real refunded
        text source_chat_id
    }
    CLAIM_EVENTS {
        int id PK
        text claim_id
        text from_status
        text to_status
        text actor
        text note
    }
    NOTIFICATIONS {
        int id PK
        int user_id
        text claim_id
        text text
        text delivered_at
    }
    AUTH_SESSIONS {
        text token PK
        int user_id
    }
    USER_PREFS {
        int user_id PK
        text lang
        text tone
        text verbosity
        text notify_channel
    }
```

`AUTH_SESSIONS` i `USER_PREFS` wskazują konta z fixtures (`user_id`), a nie tabelę `users`, dlatego nie mają relacji.
Schemat tworzy `Database.init()` (idempotentnie). Seed dodaje reklamację **R-1** (u2, zamówienie 1004) w stanie
`awaiting_human_review`, żeby kolejka pracownika nie była pusta.

## Sesja SDK: `SQLiteSession` per (user, czat)

```mermaid
flowchart LR
    U1[u1] --> S1["session_id = u1:a1b2c3<br/>czat A"]
    U1 --> S2["session_id = u1:d4e5f6<br/>czat B"]
    U2[u2] --> S3["session_id = u2:7a8b9c<br/>czat C"]
    S1 & S2 & S3 --> F[(app.db<br/>agent_sessions / agent_messages)]
```

- Klucz sesji składa **serwer** z `user_id` (z cookie) i `chat_id`. Znajomość cudzego `chat_id` nic nie daje, bo
  `ChatService.get(chat_id, user_id)` zwraca "nie znaleziono" dla cudzych czatów.
- Klient wysyła tylko nową wiadomość. Historię dokłada SDK (`Runner.run(..., session=...)`).
- `session_for()` w `shop_agents/turn.py` tworzy sesję na żądanie; nie ma obiektów sesji w pamięci procesu.

### Limit historii wysyłanej do modelu

```python
SESSION_LIMIT = 20                    # ostatnie 20 elementów sesji
RunConfig(session_settings=SessionSettings(limit=20),
          session_input_callback=keep_complete_turns)
```

Limit może uciąć turę w środku (np. zostanie wynik narzędzia bez jego wywołania, co Responses API odrzuca).
`keep_complete_turns` przycina okno do pierwszej wiadomości użytkownika. To, co wypadło z okna, odtwarzają **fakty**
(wstrzykiwane do instrukcji) i narzędzie `search_my_chats`.

## Fakty z rozmowy (`ConversationFacts`)

| Pole | Typ | Ustawiają |
|---|---|---|
| `active_order_id` | `int \| None` | `remember_order`, `create_claim` |
| `active_claim_id` | `str \| None` | `remember_claim`, `create_claim` |
| `issue` | `str \| None` | `remember_issue` |
| `notes` | `list[str]` (max 5) | `remember_note` |

Obieg: `prepare_context` wczytuje z `chat_state` -> **jedna instancja** w `AppContext` widziana przez triage,
specjalistów po handoffie i agenta `faq` jako narzędzie -> blok "Fakty z tej rozmowy" w instrukcjach ->
`finish_turn` zapisuje z powrotem. Front pokazuje fakty w panelu bocznym (`GET /api/chats/{id}` i zdarzenie `done`).

## Wyszukiwanie rozmów (FTS5)

`SQLiteSession` trzyma elementy jako JSON, więc do wyszukiwania `record_turn` kopiuje **tylko teksty user/assistant**
do `messages` i do indeksu `messages_fts` (`unicode61 remove_diacritics 2`).

| Krok | Opis |
|---|---|
| Zapytanie | `fts_query()`: słowa >= 3 znaki, skrócone o 2 znaki (min. 4), prefiksy `"pacz"*`, łączone `OR` |
| Ranking | `bm25(messages_fts)` |
| Wynik | `chat_id`, tytuł, `user_id`, rola, data, `snippet` z podświetleniem `[...]` |
| Zakres klienta | zawsze `m.user_id = własny`; bieżący czat pomijany (`exclude_chat_id`) |
| Zakres pracownika | wszyscy lub jeden klient (`user_id`), wymaga `chats:read_all` |
| Stronicowanie | `limit` (1-20), `offset` |

Prefiksy zastępują stemming (FTS5 nie zna polskiej odmiany): "paczce" i "paczka" trafiają w to samo `pacz*`.
Ograniczenie: krótkie lub nieregularne odmiany mogą nie pasować.

## Preferencje

`PREF_CHOICES` w `services/prefs.py` jest jedynym źródłem dozwolonych wartości dla tool `update_preferences`
i `PATCH /api/me/preferences`.

| Klucz | Wartości | Domyślnie |
|---|---|---|
| `lang` | `pl`, `en` | `pl` |
| `tone` | `formalny`, `swobodny` | `swobodny` |
| `verbosity` | `krótko`, `szczegółowo` | `krótko` |
| `notify_channel` | `email`, `sms`, `brak` | `email` |

Kanał powiadomień jest tylko deklaratywny (trafia do instrukcji), nie ma realnej wysyłki.
