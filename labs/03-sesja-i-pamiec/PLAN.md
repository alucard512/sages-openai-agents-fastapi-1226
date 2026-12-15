# Plan: sesja i pamięć w asystencie sklepu (lab 03)

> Status: **ZAIMPLEMENTOWANE** (testy bez modelu zielone; weryfikacja z modelem po stronie użytkownika). Przebieg, decyzje w trakcie i odstępstwa od planu: [PROGRESS.md](PROGRESS.md).
> Decyzje podjęte interaktywnie są w sekcji 2 (D1-D23). Sekcja 3 zbiera to, co **nadal wymaga Twojej odpowiedzi** (P2, P3, P6-P9; numeracja bez zmian, P1/P4/P5 rozstrzygnięte).

## 1. Cel

Demo asystenta sklepu z **pamięcią**: trwała historia czatów per użytkownik, odtwarzanie bieżącego
czatu po F5 przez API, dynamiczne instrukcje z kontekstu, współdzielony stan rozmowy,
przeszukiwanie dawnych rozmów oraz **trwała maszyna stanów reklamacji** z bramką człowieka.

| # | Wymaganie (z zamówienia) | Gdzie w planie |
|---|---|---|
| 1 | Usługi jak w lab 02 (users, orders, faq, claims) | 4, 5 |
| 2 | `SQLiteSession` per user, historia czatów, bieżący czat po F5 przez API | 4, 9 |
| 3 | FastAPI, "logowanie" jako u1 / u2 / pracownik (mini RBAC) | 5, 9 |
| 4 | Dynamiczne instrukcje z `AppContext` (imię, lang, preferencje) | 6 |
| 5 | Tools: orders, claims, faq | 8 |
| 6 | Aktualizacja preferencji przez tool | 6.2 |
| 7 | Obiekt stanu/faktów z rozmowy współdzielony przez subagentów i handoffy | 7 |
| 8 | Tool do przeszukiwania wcześniejszych rozmów | 10 |
| 9 | Graf/maszyna stanów reklamacji: przyjęte -> auto-review -> bramka człowieka -> accept/reject + tools dla user/pracownika | 11 |

## 2. Decyzje podjęte

| ID | Temat | Decyzja |
|---|---|---|
| D1 | Sesje | `SQLiteSession` **per (user, czat)**, `session_id = "u{user_id}:{chat_id}"`, **jeden plik** `data/app.db` (tabele SDK + własne) |
| D2 | Usługi | **Kopia do lab 03, rozszerzona** (własne `services/` i fixtures; `compare-flows` ma myślnik, więc nie importujemy); `claims` przechodzi na SQLite |
| D3 | Topologia agentów | **Hybryda**: `triage` + handoff do `orders`, `claims` + `faq` jako `as_tool` |
| D4 | Start tury | **Zawsze od `triage`** (historia z sesji daje kontekst; unikamy "uwięzienia" w claims z lab 02) |
| D5 | RBAC | **Uprawnienia per rola** (sprawdzane w narzędziach *i* w serwisach) **oraz osobny agent `staff`** dla pracownika (potwierdzone: P4) |
| D6 | Preferencje | Tool `update_preferences` **dostępny na każdym agencie** |
| D7 | Klucze preferencji | `lang` (pl/en), `tone` (formalny/swobodny), `verbosity` (krótko/szczegółowo), `notify_channel` (email/sms/brak) |
| D8 | Fakty z rozmowy | Tools `remember_*` wołane przez agentów; obiekt w `AppContext`, zapis per czat w SQLite |
| D9 | Auto-review | **Reguły + LLM**: łatwe przypadki auto-akceptowane, reszta: rekomendacja LLM -> bramka człowieka |
| D10 | Reguła auto-accept | `kind=zwrot` **i** w oknie 14 dni **i** kwota <= 200 zł **i** brak duplikatu |
| D11 | Konta | Klienci **u1, u2, u3** (jak w lab 02) + pracownicy **e1, e2** |
| D12 | Uprawnienia pracownika | Kolejka reklamacji + szczegóły; przejmij i rozstrzygnij; podgląd zamówień klienta; przeszukiwanie rozmów klientów. Narzędzia listujące/szukające mają **filtry, `limit`, `offset`** |
| D13 | Wyszukiwanie rozmów | **SQLite FTS5** na własnej tabeli `messages` |
| D14 | Front | **Swagger `/docs`** + front bez bundlera: osobne statyczne strony HTML, **Preact + htm + signals z CDN (esm.sh, import map)**, współdzielone moduły JS |
| D15 | Dodatki w zakresie | Auto-review **w tle** (`BackgroundTasks`), **powiadomienie klienta** o zmianie statusu, **auto-refund** po accept zwrotu, **streaming SSE** |
| D16 | Logowanie | Tabela `auth_sessions` w SQLite (przetrwa restart i `--reload`) |
| D17 | Historia po F5 | Wiadomości **+ zwijane wywołania narzędzi** (API zwraca typ elementu, front zwija szczegóły) |
| D18 | Nazwy stanów | Angielskie identyfikatory w DB/API, polskie etykiety w UI |
| D19 | Tytuł czatu | Pierwsza wiadomość użytkownika, ucięta (bez LLM) |
| D20 | Limit historii | `SessionSettings(limit=N)` + callback `keep_complete_turns`; **stan faktów** pełni rolę pamięci tego, co wypadło z okna (P1: bez osobnego podsumowania; wartość N: P2) |
| D21 | Podsumowanie przy skracaniu (P1) | **Bez osobnego podsumowania LLM** - wystarczy obiekt faktów w instrukcjach |
| D22 | Agent pracownika (P4) | **Jeden agent `staff`** (bez handoffów), niewidoczny dla klienta |
| D23 | Refund (P5) | Klienckie `refund` z lab 02 **usunięte**; zwrot pieniędzy tylko jako efekt przejścia grafu do `accepted` |

## 3. Pytania otwarte (do Twojej odpowiedzi)

| ID | Pytanie | Moja propozycja (niezatwierdzona) |
|---|---|---|
| P2 | Wartość `N` w `SessionSettings(limit=N)` | 20 elementów (call + output liczą się osobno) |
| P3 | Gdzie leży kod: bezpośrednio w `labs/03-sesja-i-pamiec/` czy w podkatalogu (jak `compare-flows/`)? | Bezpośrednio w katalogu labu |
| P6 | Zakres faktów (sekcja 7): proponowane pola wystarczą? | Patrz tabela w sekcji 7 |
| P7 | Fixtures reklamacji na starcie (sekcja 11.5) - czy takie zestawienie jest OK? | R-1 w `awaiting_human_review`, żeby kolejka pracownika nie była pusta |
| P8 | Front ładuje Preact z CDN (`esm.sh`) - wymaga internetu na szkoleniu. Akceptowalne? | Tak (zgodnie z Twoim opisem), z przypięciem wersji |
| P9 | Po F5 skąd front wie, który czat jest bieżący? | Id czatu w URL (`chat.html#<chat_id>`), a gdy brak - ostatnio aktualizowany czat z `GET /api/chats` |

**Poza zakresem (propozycja):** evale jak w lab 02, wycofanie zgłoszenia przez klienta, hasła/prawdziwe uwierzytelnianie,
realna wysyłka powiadomień (email/sms), wielu workerów uvicorn, usuwanie czatów.

## 4. Architektura

```mermaid
flowchart LR
    B[Przeglądarka<br/>Preact + htm] -->|cookie auth_session| API[FastAPI]
    API --> RBAC{RBAC<br/>role + uprawnienia}
    RBAC --> CTX[AppContext]
    CTX --> AG[Agenci SDK<br/>triage / orders / claims / faq / staff]
    AG --> TL[Tools]
    TL --> SV[Serwisy]
    SV --> DB[(data/app.db<br/>SQLite)]
    AG <-->|Runner.run session=...| SS[SQLiteSession<br/>u1:chatA]
    SS --> DB
    API -->|BackgroundTasks| GR[Graf reklamacji<br/>auto-review]
    GR --> SV
```

### Co gdzie żyje

| Dane | Miejsce | Trwałe? |
|---|---|---|
| Konta, zamówienia, FAQ | fixtures w pamięci (`services/fixtures.py`, jak lab 02) | nie (stałe dane przykładowe) |
| Rola i uprawnienia | stałe w kodzie (`rbac.py`) | nie (kod) |
| Preferencje użytkownika | SQLite `user_prefs` | tak |
| Sesje logowania | SQLite `auth_sessions` | tak |
| Elementy rozmowy dla modelu | SQLite, tabele SDK `agent_sessions`/`agent_messages` (`SQLiteSession`) | tak |
| Lista czatów, tytuły | SQLite `chats` | tak |
| Teksty wiadomości do wyszukiwania | SQLite `messages` + `messages_fts` | tak |
| Fakty z rozmowy | SQLite `chat_state` (JSON per czat) | tak |
| Reklamacje, zdarzenia grafu | SQLite `claims`, `claim_events` | tak |
| Powiadomienia dla klienta | SQLite `notifications` | tak |

## 5. Użytkownicy, logowanie, mini RBAC

### Konta (fixtures)

| Login | user_id | Rola | Uwagi |
|---|---|---|---|
| u1 | 1 | customer | Anna Kowalska - zamówienia 1001, 1002, 1005, 1006 |
| u2 | 2 | customer | Jan Nowak - zamówienia 1003, 1004 |
| u3 | 3 | customer | Ewa Wiśniewska - bez zamówień |
| e1 | 101 | employee | pracownik (imię do ustalenia w fixtures) |
| e2 | 102 | employee | drugi pracownik - pokazuje blokadę `under_review` |

### Logowanie (jak lab 01, ale trwałe)

- `GET /api/users` - lista do wyboru, `POST /login {user_id}` -> token w `auth_sessions` + cookie `httponly`,
  `POST /logout`, `GET /api/me`.
- Tożsamość **wyłącznie z cookie** (nigdy z body ani z promptu).

### Uprawnienia

| Uprawnienie | customer | employee |
|---|:-:|:-:|
| `orders:read_own` | tak | - |
| `orders:read_all` | - | tak |
| `claims:create_own` / `claims:read_own` | tak | - |
| `claims:read_all` | - | tak |
| `claims:review` (przejmij, accept, reject) | - | tak |
| `chats:read_own` / `prefs:write_own` | tak | tak |
| `chats:read_all` | - | tak |

Egzekwowanie na **dwóch poziomach** (obrona w głąb):

1. **Narzędzia** - `function_tool(is_enabled=...)` ukrywa narzędzie przed modelem, gdy rola nie ma uprawnienia
   (agent `staff` ma w ogóle inny zestaw niż agenci klienta).
2. **Serwisy** - każda metoda dostaje `Actor` (user_id + uprawnienia) i sama odrzuca naruszenie; to zabezpiecza też REST.

Cudze zasoby klienta nadal zwracają "nie znaleziono" (jak w lab 02).

## 6. AppContext i dynamiczne instrukcje

### 6.1 AppContext

```python
@dataclass
class AppContext:
    user: UserProfile            # user_id, name, email, role, lang, tone, verbosity, notify_channel
    chat_id: str
    perms: frozenset[str]
    facts: ConversationFacts     # JEDEN obiekt współdzielony: triage, handoffy, as_tool
    notifications: list[str]     # niedoręczone zmiany statusu (sekcja 11.4)
    # serwisy: users, orders, faq, claims (graf), chats/search, prefs
    calls: list[str]             # nazwy narzędzi do logów/testów (jak lab 02)
```

- Model **nie widzi** kontekstu - dostaje tylko to, co wstrzykną instrukcje.
- Kontekst budowany na każde żądanie z cookie + bazy, a po turze zapisujemy `facts` i zmienione dane.

### 6.2 Dynamiczne instrukcje

`instructions(base)` zwraca funkcję `(ctx, agent) -> str` składającą:

| Blok | Źródło | Przykład |
|---|---|---|
| Rola agenta | stała per agent | "Jesteś agentem reklamacji..." |
| Klient | `ctx.user` | "Klient: Anna Kowalska (rola: customer)" |
| Preferencje | `ctx.user.lang/tone/verbosity` | "Odpowiadaj po angielsku, formalnie, krótko" |
| Fakty rozmowy | `ctx.facts` | "Aktywne zamówienie: 1006; problem: nie działa" |
| Powiadomienia | `ctx.notifications` | "Zgłoszenie R-3 zostało zaakceptowane" |

- Instrukcje są funkcją, więc liczone **przy każdym wywołaniu modelu** (w SDK 0.27 wywołanie `get_system_prompt`
  jest w pętli `run_loop`) - zmiana preferencji w trakcie tury działa od następnego wywołania modelu.
  **Do potwierdzenia testem** (pierwszy test integracyjny etapu 3).
- `update_preferences` zapisuje do SQLite **i** aktualizuje `ctx.user`, żeby zmiana była widoczna od razu.

### 6.3 Tool `update_preferences`

| Parametr | Typ | Walidacja |
|---|---|---|
| `lang` | `Literal["pl","en"] \| None` | enum |
| `tone` | `Literal["formalny","swobodny"] \| None` | enum |
| `verbosity` | `Literal["krótko","szczegółowo"] \| None` | enum |
| `notify_channel` | `Literal["email","sms","brak"] \| None` | enum |

Tylko pola podane (nie-`None`) są zmieniane; zwraca aktualny komplet preferencji. Tool jest na **każdym** agencie (D6).

## 7. Stan/fakty z rozmowy

Jeden typowany obiekt `ConversationFacts` w `AppContext` - **ta sama instancja** widzą triage, agenci po handoffie
i agenci uruchamiani jako `as_tool` (kontekst jest przekazywany dalej przez SDK; **do potwierdzenia testem**).

| Pole (propozycja, P6) | Typ | Po co |
|---|---|---|
| `active_order_id` | `int \| None` | o którym zamówieniu mowa, żeby nie dopytywać |
| `active_claim_id` | `str \| None` | bieżące zgłoszenie |
| `issue` | `str \| None` | opis problemu podany przez klienta |
| `notes` | `list[str]` | krótkie fakty swobodne (max kilka, np. "klient woli kuriera") |

- Tools `remember_*` (np. `remember_order(order_id)`, `remember_claim(claim_id)`, `remember_issue(text)`, `remember_note(text)`)
  na **każdym** agencie klienta; zwracają aktualny stan.
- Zapis: tabela `chat_state(chat_id, facts_json, updated_at)` po każdej turze; odczyt na początku tury.
- Wstrzykiwanie: blok "Fakty rozmowy" w dynamicznych instrukcjach (sekcja 6.2).
- Rola przy skracaniu historii (D20): fakty zostają, nawet gdy stare wiadomości wypadną z okna.

## 8. Agenci i narzędzia

```mermaid
flowchart TB
    subgraph Klient[customer]
      T[triage] -->|handoff| O[orders]
      T -->|handoff| C[claims]
      T -->|as_tool check_policy_rules| F[faq]
    end
    subgraph Pracownik[employee]
      S[staff]
    end
```

| Agent | Dla roli | Narzędzia domenowe | Wspólne (D6, D8, D13) |
|---|---|---|---|
| `triage` | customer | handoffy + `faq` jako `check_policy_rules` | `update_preferences`, `remember_*`, `search_my_chats` |
| `orders` | customer | `get_user_orders`, `get_order`, `get_tracking` | j.w. |
| `claims` | customer | `create_claim`, `get_user_claims`, `get_claim_status` | j.w. |
| `faq` | customer (as_tool) | `search_rules` | - |
| `staff` | employee | patrz niżej | `update_preferences`, `remember_*`, `search_chats` |

### Narzędzia `staff` (pracownik)

| Tool | Uprawnienie | Parametry | Efekt |
|---|---|---|---|
| `list_claims_queue` | `claims:read_all` | `status?`, `user_id?`, `limit`, `offset` | lista zgłoszeń ze stronicowaniem |
| `get_claim` | `claims:read_all` | `claim_id` | szczegóły + rekomendacja LLM + zdarzenia |
| `take_claim` | `claims:review` | `claim_id` | `awaiting_human_review` -> `under_review` (przypisanie) |
| `decide_claim` | `claims:review` | `claim_id`, `decision` (accept/reject), `reason` | `under_review` -> `accepted`/`rejected` |
| `get_customer_orders` | `orders:read_all` | `user_id`, `limit`, `offset` | zamówienia klienta |
| `search_chats` | `chats:read_all` | `query`, `user_id?`, `limit`, `offset` | FTS po rozmowach klientów |

### Zmiany względem lab 02

- `refund` znika z narzędzi klienta (D23) - zwrot pieniędzy wynika z przejścia grafu.
- `create_claim` nie zwraca już "przyjęty/w trakcie", tylko stan grafu (`received`) i uruchamia auto-review.
- Wszystkie prompty i komentarze po polsku (konwencja repo), jeden `OPENAI_MODEL`.

## 9. API FastAPI

| Metoda | Ścieżka | Uprawnienie | Opis |
|---|---|---|---|
| GET | `/api/users` | publiczne | lista kont do logowania |
| POST | `/login`, `/logout` | - | cookie sesji |
| GET | `/api/me` | zalogowany | profil + rola + uprawnienia + preferencje |
| PATCH | `/api/me/preferences` | `prefs:write_own` | zmiana preferencji (ten sam walidator co tool) |
| GET | `/api/chats` | `chats:read_own` | lista czatów (id, tytuł, `updated_at`), najnowsze pierwsze |
| POST | `/api/chats` | `chats:read_own` | nowy pusty czat |
| GET | `/api/chats/{id}` | właściciel | **F5**: metadane + elementy rozmowy (wiadomości + wywołania narzędzi z typem) |
| POST | `/api/chats/{id}/messages` | właściciel | tura bez streamingu (JSON) |
| POST | `/api/chats/{id}/stream` | właściciel | tura ze streamingiem **SSE** (delty tekstu, `tool_called`, `handoff`, `done`) |
| GET | `/api/chats/{id}/facts` | właściciel | podgląd faktów (panel dydaktyczny) |
| GET | `/api/claims` | wg roli | klient: własne; pracownik: wszystkie + filtry `status`, `user_id`, `limit`, `offset` |
| GET | `/api/claims/{id}` | wg roli | szczegóły + zdarzenia |
| POST | `/api/claims/{id}/take` | `claims:review` | przejęcie |
| POST | `/api/claims/{id}/decision` | `claims:review` | `{decision, reason}` |
| GET | `/api/search/chats` | `chats:read_own` / `read_all` | `q`, `user_id?` (tylko pracownik), `limit`, `offset` |

- Własność czatu: `chats.user_id == current_user` (obce `chat_id` -> 404). `session_id` budowany po stronie serwera
  z `user_id` + `chat_id`, więc znajomość cudzego identyfikatora nic nie daje.
- Timeout tury i obsługa błędów jak w lab 01 (`asyncio.wait_for`, JSON 500 bez szczegółów).
- Zależności przez `Depends` + `dependency_overrides` w testach (jak w lab 01).

### Przebieg tury (z odtworzeniem po F5)

```mermaid
sequenceDiagram
    participant B as Przeglądarka
    participant A as FastAPI
    participant D as SQLite
    participant R as Runner (agenci)
    B->>A: GET /api/chats/{id}  (F5)
    A->>D: chats + SQLiteSession.get_items()
    A-->>B: historia (wiadomości + narzędzia)
    B->>A: POST /api/chats/{id}/stream {message}
    A->>D: wczytaj prefs, facts, notifications
    A->>R: Runner.run_streamed(triage, msg, session, context=AppContext)
    R->>D: sesja (items), narzędzia (claims, prefs, facts)
    R-->>B: SSE: delty, tool_called, handoff
    A->>D: zapisz facts, messages(+FTS), updated_at, tytuł (1. tura)
    A-->>B: SSE: done
```

## 10. Wyszukiwanie wcześniejszych rozmów

- Własna tabela `messages(id, chat_id, user_id, role, text, created_at)` + wirtualna `messages_fts` (FTS5, ranking `bm25`).
  `SQLiteSession` trzyma elementy w JSON-ie - do wyszukiwania kopiujemy **tylko teksty user/assistant** po każdej turze.
- Tool klienta `search_my_chats(query, limit, offset)`: zawsze filtr `user_id = ctx.user.user_id` (z kontekstu, nie od modelu).
- Tool pracownika `search_chats(query, user_id?, limit, offset)`: wymaga `chats:read_all`.
- Wynik: `chat_id`, tytuł, data, `snippet` z podświetleniem, `role` - bez pełnych rozmów (model może poprosić o więcej osobnym narzędziem).
- Polskie odmiany słów: tokenizer `unicode61` + prefiksy (`slowo*`) zamiast stemmingu - ograniczenie opisane w kodzie.

## 11. Maszyna stanów reklamacji

### 11.1 Stany i przejścia

```mermaid
stateDiagram-v2
    [*] --> received: create_claim (klient)
    received --> auto_review: zadanie w tle startuje review
    auto_review --> accepted: reguły OK<br/>(zwrot, okno 14 dni, ≤ 200 zł, brak duplikatu)
    auto_review --> awaiting_human_review: LLM wydaje rekomendację
    awaiting_human_review --> under_review: take_claim (pracownik)
    under_review --> accepted: decide accept
    under_review --> rejected: decide reject (powód wymagany)
    accepted --> [*]
    rejected --> [*]
```

| Z | Do | Kto / co wyzwala | Warunek | Efekt uboczny |
|---|---|---|---|---|
| (brak) | `received` | klient (`create_claim`) | walidacje z lab 02: własność, dostarczone, termin, brak duplikatu | zdarzenie + zadanie w tle |
| `received` | `auto_review` | system (zadanie w tle) | start review | zdarzenie |
| `auto_review` | `accepted` | system (reguły) | zwrot + okno + <= 200 zł + brak duplikatu | **auto-refund**, powiadomienie |
| `auto_review` | `awaiting_human_review` | system (agent LLM `reviewer`) | pozostałe przypadki | zapis rekomendacji (`accept`/`reject`/`unclear` + uzasadnienie + flagi) |
| `awaiting_human_review` | `under_review` | pracownik (`take_claim`) | `claims:review`; zgłoszenie bez przypisania | przypisanie `assignee_id` |
| `under_review` | `accepted` | pracownik (`decide_claim`) | **tylko przypisany pracownik** | auto-refund dla `zwrot`, powiadomienie |
| `under_review` | `rejected` | pracownik (`decide_claim`) | tylko przypisany; `reason` niepusty | powiadomienie |

- Każde inne przejście -> błąd domenowy (np. `accepted` -> `rejected`, `e2` decyduje o zgłoszeniu `e1`).
- Silnik to **zwykła tabela dozwolonych przejść + jedna funkcja `transition(claim, to, actor, note)`** - jeden punkt zmiany stanu,
  który zapisuje stan i zdarzenie **w jednej transakcji**. Bez frameworka grafowego.
- Zgłoszenie typu `reklamacja` nigdy nie jest auto-akceptowane (zawsze `awaiting_human_review`).

### 11.2 Auto-review w tle (D15)

- `create_claim` zwraca od razu `received`; `BackgroundTasks` uruchamia `auto_review(claim_id)`:
  1. **Reguły** (kod, deterministyczne) - jeśli spełnione -> `accepted`.
  2. W przeciwnym razie **agent `reviewer`** (`output_type=ReviewRecommendation`, bez narzędzi, dostaje dane zgłoszenia i zamówienia)
     -> zapis rekomendacji -> `awaiting_human_review`.
- Błąd LLM nie gubi zgłoszenia: zostaje `received` ze zdarzeniem błędu i można ponowić (szczegół do ustalenia przy implementacji).
- Status zmienia się po stronie serwera niezależnie od czatu, więc klient widzi zmianę po odświeżeniu / następnym pytaniu.

### 11.3 Zdarzenia (audyt)

`claim_events(id, claim_id, from_status, to_status, actor, note, created_at)`, `actor` np. `user:1`, `system:rules`,
`agent:reviewer`, `staff:101`. Zwracane w `get_claim` / `GET /api/claims/{id}`.

### 11.4 Powiadomienie klienta

- Przy przejściu do `accepted`/`rejected` zapis w `notifications(user_id, claim_id, text, delivered_at NULL)`.
- Na początku następnej tury klienta (dowolny czat) niedoręczone powiadomienia trafiają do `ctx.notifications`
  -> blok w instrukcjach ("poinformuj klienta, że...") -> po turze `delivered_at = now`.
- Respektuje `notify_channel` tylko deklaratywnie (bez realnej wysyłki) - w treści: "zgodnie z preferencją: email".

### 11.5 Fixtures reklamacji (P7)

| Zgłoszenie | Stan startowy | Po co |
|---|---|---|
| R-1 (u2, zamówienie 1004, reklamacja "mysz przestała działać") | `awaiting_human_review` | niepusta kolejka pracownika od startu |

Pozostałe powstają w demie. Dla zamówień: 1006 (u1, 159 zł) -> ścieżka auto-accept, 1003 (u2, 899 zł) -> ścieżka z człowiekiem.

## 12. Schemat bazy

```mermaid
erDiagram
    auth_sessions }o--|| USERS : "user_id"
    user_prefs ||--|| USERS : "user_id"
    chats }o--|| USERS : "user_id"
    chats ||--o{ messages : "chat_id"
    chats ||--|| chat_state : "chat_id"
    chats ||--|| agent_sessions : "session_id u{uid}:{chat_id}"
    agent_sessions ||--o{ agent_messages : "SDK"
    claims }o--|| USERS : "user_id"
    claims ||--o{ claim_events : "claim_id"
    notifications }o--|| claims : "claim_id"
```

`USERS` to fixtures w kodzie (nie tabela). Tabele `agent_sessions`/`agent_messages` tworzy SDK.
Inicjalizacja schematu i seedu przy starcie aplikacji (idempotentna).

## 13. Struktura plików

Nie nazywamy żadnego pakietu `agents` (zasłoniłby SDK) - stąd `shop_agents/` jak w lab 02. Lokalizacja: P3.

```
labs/03-sesja-i-pamiec/
  PLAN.md
  main.py                 # uvicorn (jak lab 01)
  app.py                  # create_app(), trasy
  deps.py                 # providery Depends, CurrentUser, wymagania uprawnień
  schemas.py              # modele Pydantic API
  rbac.py                 # role, uprawnienia, Actor
  db.py                   # połączenie, schemat, seed
  run_chat.py             # CLI: jedna rozmowa w terminalu + zakomentowany blok logów (konwencja AGENTS.md)
  services/               # users, orders, faq (fixtures) | claims (graf, SQLite), chats, prefs, notifications
  shop_agents/            # context.py, instructions.py, tools_*.py, triage/orders/claims/faq/staff/reviewer
  public/                 # login.html, chat.html, staff.html + js/ (api.js, store.js, komponenty)
  data/                   # app.db (w .gitignore)
  tests/                  # pytest bez modelu i sieci
  pytest.ini
```

Do `.gitignore`: `labs/03-sesja-i-pamiec/data/`. Konwencje AGENTS.md: shebang, `load_dotenv()` po importach,
`os.environ["OPENAI_MODEL"]`, komentarze/prompty po polsku, w skryptach z `result` zakomentowany krok z logami rozmowy.
Nowe zmienne (np. `DB_PATH`) dopisać do `.env.example`.

## 14. Front (D14)

| Plik | Rola |
|---|---|
| `public/login.html` | wybór konta u1 / u2 / u3 / e1 / e2, `POST /login` |
| `public/chat.html` | lista czatów (sidebar), okno rozmowy ze streamingiem, zwijane wywołania narzędzi, panel preferencji i faktów |
| `public/staff.html` | kolejka reklamacji (filtry, stronicowanie), szczegóły + zdarzenia, przejmij / zaakceptuj / odrzuć, czat z agentem `staff` |
| `public/js/api.js` | `fetch` z obsługą 401 -> redirect do `login.html`, klient SSE |
| `public/js/store.js` | współdzielone `signal`-e (użytkownik, czaty, bieżący czat) |
| `public/js/*.js` | współdzielone komponenty (`htm` + Preact) |

Import map w każdym HTML-u: `preact`, `preact/`, `@preact/signals`, `htm/preact` z `https://esm.sh` (wersje przypięte;
`@preact/signals` musi używać tej samej instancji `preact` - parametr `?external=preact` **do zweryfikowania**).
Swagger `/docs` zostaje do ręcznych prób API.

## 15. Scenariusze demo

| # | Scenariusz | Pokazuje |
|---|---|---|
| 1 | u1: "Gdzie jest paczka 1002?" -> **F5** | historia czatu z API, bieżący czat po odświeżeniu |
| 2 | u1: "Mów do mnie po angielsku i krótko" | `update_preferences` + dynamiczne instrukcje |
| 3 | u1 w nowym czacie: "Co ustalaliśmy o paczce?" | `search_my_chats` (FTS) |
| 4 | u1: "Chcę zwrot powerbanka 1006" | fakty (`remember_*`), `create_claim`, auto-accept, auto-refund, bez człowieka |
| 5 | u2: "Chcę zwrot monitora 1003" | auto-review LLM -> `awaiting_human_review` |
| 6 | e1: kolejka -> `take_claim` -> `decide_claim` accept | bramka człowieka, audyt zdarzeń |
| 7 | e2 próbuje zdecydować o zgłoszeniu przejętym przez e1 | blokada `under_review` |
| 8 | u2 po decyzji pyta o cokolwiek | powiadomienie o zmianie statusu |
| 9 | u1 prosi o cudzą reklamację / o narzędzia pracownika | RBAC: "nie znaleziono" / brak narzędzia |
| 10 | restart serwera | logowanie, czaty, reklamacje nadal są |

## 16. Testy (bez modelu i sieci)

| Obszar | Co sprawdzamy |
|---|---|
| Maszyna stanów | każde dozwolone i zabronione przejście, atomowość stan+zdarzenie, blokada przypisania |
| Reguły auto-review | tabela przypadków (zwrot/reklamacja, okno, kwota, duplikat) |
| RBAC | macierz rola x uprawnienie, narzędzia `is_enabled`, REST 403/404 |
| Sesje | izolacja `u1:*` vs `u2:*`, własność czatu, F5 zwraca ten sam stan |
| FTS | ranking, snippet, filtr `user_id`, `limit`/`offset` |
| Preferencje i fakty | walidacja enumów, zapis/odczyt, wstrzyknięcie do instrukcji (funkcja instrukcji wołana ręcznie) |
| API | `dependency_overrides` z fałszywym runnerem (jak lab 01), SSE jako lista zdarzeń |
| Weryfikacja z modelem | ręcznie wg scenariuszy z sekcji 15 (po Twojej decyzji o uruchomieniu) |

## 17. Etapy implementacji

| Etap | Zakres | Gotowe, gdy |
|---|---|---|
| 1 | `db.py`, fixtures, serwisy (users z rolą, orders, faq, prefs), `rbac.py`, testy | pytest zielony |
| 2 | Graf reklamacji (`claims`, `claim_events`, `transition`, reguły), testy | wszystkie przejścia pokryte |
| 3 | `AppContext`, dynamiczne instrukcje, tools, agenci customer (hybryda), `run_chat.py` | rozmowa w terminalu z pamięcią i prefs |
| 4 | `staff`, `reviewer`, auto-review w tle, powiadomienia, auto-refund | scenariusze 4-8 działają |
| 5 | FastAPI: logowanie, czaty, F5, stream SSE, REST reklamacji, wyszukiwanie | `/docs` działa, testy API |
| 6 | Front Preact (login, chat, staff) | scenariusze 1-10 przechodzą w przeglądarce |
| 7 | Weryfikacja z modelem, README/uwagi, porządki | - |

## 18. Ryzyka

| Ryzyko | Mitygacja |
|---|---|
| `SQLiteSession` + `asyncio` + wiele połączeń do jednego pliku (blokady) | tryb WAL, krótkie transakcje, jedno połączenie na operację; sprawdzić w etapie 3 |
| Skracanie historii tnie parę call/output (błąd Responses API) | callback `keep_complete_turns` + test |
| Model woła `remember_*` nieregularnie | instrukcja w promptach + fakty nie są jedynym źródłem prawdy (sesja nadal trzyma historię) |
| Auto-review w tle ginie przy restarcie serwera | zgłoszenie zostaje `received`; przy starcie ponawiamy zaległe |
| Hybryda: zmiana tematu (0/3 w lab 02) | D4: start zawsze od triage |
| CDN `esm.sh` niedostępny | P8; przypięte wersje, ewentualnie lokalna kopia modułów |
