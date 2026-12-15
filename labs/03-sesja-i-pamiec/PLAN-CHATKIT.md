# Plan: wersja ChatKit obok istniejącego API (Lab 03)

> Status: **ZAIMPLEMENTOWANE** (backend zweryfikowany testami i na żywym modelu; front czeka na weryfikację w przeglądarce). Powstał 2026-12-15. Przebieg i decyzje: [PROGRESS-CHATKIT.md](PROGRESS-CHATKIT.md).
> Powiązane: [PLAN.md](PLAN.md) (oryginalny plan), [PROGRESS.md](PROGRESS.md), [docs/README.md](docs/README.md) (architektura obecnej wersji).

## 1. Cel

Dodać **drugi interfejs** do tego samego sklepu: backend zgodny z protokołem **ChatKit** (serwer `openai-chatkit` + Agents SDK) i ekrany klienta/pracownika oparte o komponent `<openai-chatkit>`.
Istniejące `/api/*` i front Preact zostają **bez zmian** – służą do porównania.

Zasada: **te same funkcje, te same usługi, inny „transport + UI"**. Porównujemy:

- ile kodu pisze się samemu (SSE, historia, F5, lista czatów, renderowanie narzędzi),
- co daje ChatKit „z pudełka" (wątki, historia, streaming, anulowanie, retry, feedback, motyw),
- co zyskujemy dzięki **widgetom i akcjom** (karty, formularze, przyciski bez udziału modelu).

## 2. Ważne ustalenia z researchu (stan na 2026-12-15)

| Fakt | Skutek dla planu |
|---|---|
| ChatKit ma 2 tryby: (A) workflow z Agent Buildera hostowany przez OpenAI, (B) **własny serwer** | Agent Builder został wyłączony 2026-11-30 → **tylko tryb B** |
| Backend: pakiet `openai-chatkit` 1.6.6 (`Python >=3.10`, wymaga `openai-agents>=0.3.2`; mamy 0.27.0) | Dodajemy 1 zależność do `requirements.txt` |
| Front: `<script src="https://cdn.platform.openai.com/deployments/chatkit/chatkit.js">` + element `<openai-chatkit>` + `setOptions({...})` | Da się **bez bundlera** (jak obecny front); zweryfikowano, że loader eksponuje `setThreadId`, `sendUserMessage`, `sendCustomAction`, `fetchUpdates`, `showHistory`, `focusComposer`, `setComposerValue`, `setOptions` |
| `api: { url, domainKey, fetch? }` – `domainKey` obowiązkowy; na localhost wystarczy dowolny niepusty string | Auth przez własny `fetch` (`credentials: "include"`) → cookie z obecnego logowania |
| Jeden endpoint (np. `POST /ck/chatkit`) – `server.process(body, context)` zwraca stream SSE albo JSON | Cały protokół (wątki, itemy, akcje) idzie jednym POST-em |
| Brak wbudowanego SQLite `Store` (jest tylko przykładowy w pamięci) | Piszemy **`SqliteStore`** (abstrakcyjna klasa `Store`: 12 metod) |
| `simple_to_agent_input(items)` jest **async** (trzeba `await`) | Zapisane w planie, żeby nie powtórzyć błędu z dokumentacji |
| `stream_agent_response(context, result)` przyjmuje `AgentContext` **osobno** od kontekstu uruchomienia | Kontekst runu może zostać **naszym `AppContext`** (z polem `ck: AgentContext`) → istniejące narzędzia działają bez zmian |
| `stream_agent_response` **nie renderuje handoffów** | Pokażemy je sami (`RunHooks.on_handoff` → `AgentContext.add_workflow_task`) |
| Widgety: `Card`, `ListView/ListViewItem`, `Row`, `Col`, `Box`, `Text`, `Title`, `Caption`, `Markdown`, `Badge`, `Button`, `Form`, `Select`, `Input`, `Textarea`, `DatePicker`, `Checkbox`, `RadioGroup`, `Image`, `Divider`, `Icon`, `Chart`… | Wystarczy do wszystkich kart z tego planu |
| `ActionConfig(type, payload, handler="server"/"client", loadingBehavior, streaming)`; akcje serwerowe trafiają do `ChatKitServer.action(thread, action, sender, context)`; wartości pól `Form` są dołączane do `payload` wg `name` | Przyciski/formularze wywołują **usługi bezpośrednio, bez LLM** |
| Dodatkowe haki: `ProgressUpdateEvent`, `ClientEffectEvent`, `ClientToolCall` (narzędzie po stronie przeglądarki), `HiddenContextItem`, `add_feedback`, `transcribe`, `sync_action` | Wykorzystamy część (patrz §6) |
| `ThreadMetadata.metadata: dict` – wolne pole na wątek | Naturalne miejsce na **fakty z rozmowy** (zamiast tabeli `chat_state`) |

Źródła: kod paczki `openai-chatkit` 1.6.6, loader `chatkit.js`, dokumentacja OpenAI/ChatKit. **Payloady akcji pochodzą od klienta – traktujemy jako niezaufane** (§7).

## 3. Architektura

```mermaid
flowchart LR
    subgraph Browser
        L[login.html - wspólny]
        P1["Front Preact (obecny)"]
        P2["ck-chat.html / ck-staff.html<br/>&lt;openai-chatkit&gt;"]
    end
    subgraph FastAPI app.py
        A1["/api/* (obecne)"]
        A2["POST /ck/chatkit<br/>(nowe)"]
        AU[auth cookie - wspólne]
    end
    subgraph Core[Wspólne]
        SV[services/*<br/>orders, claims, prefs, faq]
        AG[shop_agents/*<br/>instrukcje, narzędzia, agenci]
    end
    subgraph CK[chatkit_app/ - nowe]
        SRV[ShopChatKitServer]
        ST[SqliteStore]
        WG[widgets + actions]
    end
    DB[(data/app.db)]
    L --> AU
    P1 --> A1 --> SV
    P2 --> A2 --> SRV
    SRV --> ST --> DB
    SRV --> AG --> SV --> DB
    SRV --> WG --> SV
```

**Zasady podziału:**

- `services/*`, `rbac.py`, `shop_agents/*` – **bez zmian** (współdzielone). Zamówienia, reklamacje, preferencje i powiadomienia są wspólne – reklamację założoną w jednym froncie widać w drugim.
- Nowy pakiet `chatkit_app/` + nowy router w `app.py` (`include_router`, jedna linia).
- Wątki ChatKit mają własne tabele (decyzja D-C2), dlatego historie obu wersji są **rozłączne** (to celowe – porównujemy mechanizmy).

## 4. Układ plików

```text
labs/03-sesja-i-pamiec/
├── chatkit_app/                 # NOWE
│   ├── __init__.py
│   ├── context.py               # CkRequestContext (actor + services), pomost do AppContext
│   ├── store.py                 # SqliteStore(Store[CkRequestContext]) + tabele ck_*
│   ├── server.py                # ShopChatKitServer: respond(), action(), add_feedback()
│   ├── widgets.py               # budowniczowie widgetów (zamówienia, reklamacje, formularze)
│   ├── actions.py               # typy akcji + handlery (bez LLM)
│   ├── tools.py                 # narzędzia „widgetowe" (show_orders, show_claim, ...)
│   └── router.py                # POST /ck/chatkit + GET /ck/chat, /ck/staff
├── public/
│   ├── ck-chat.html             # NOWE: <openai-chatkit> dla klienta
│   ├── ck-staff.html            # NOWE: <openai-chatkit> dla pracownika
│   └── js/ck-common.js          # NOWE: setOptions, fetch z cookie, obsługa zdarzeń
└── tests/test_ck_*.py           # NOWE: store, akcje, respond (bez modelu)
```

Zmiany w istniejących plikach (minimalne): `app.py` (include_router), `requirements.txt` (`openai-chatkit`), `login.html` (link „wersja ChatKit"), `.env.example` (gdy pojawi się zmienna).

## 5. Mapowanie funkcji: obecne → ChatKit

| Funkcja | Obecnie | W wersji ChatKit | Co porównamy |
|---|---|---|---|
| Logowanie / RBAC | cookie `auth_sessions`, `Actor`, `requires()` | **to samo** cookie; `Actor` w `CkRequestContext` przekazywany jako 2. arg `process()`; `Store` filtruje po `user_id` | – |
| Czat + SSE | własny `/api/chats/{id}/stream` + komponenty | `ChatKitServer.respond()` + `stream_agent_response` | ilość kodu front/back |
| Historia czatów + F5 | `GET /api/chats`, `to_ui_items` | wbudowane: `threads.list`, `items.list`, `history` w UI, `setThreadId` | ChatKit oddaje to „za darmo", ale wymaga `Store` |
| Sesja modelu | `SQLiteSession` + `keep_complete_turns` | brak `SQLiteSession`: wejście modelu = `await simple_to_agent_input(ostatnie N itemów)` | gdzie żyje „pamięć" |
| Instrukcje dynamiczne | `instructions(base, extra)` z `AppContext` | **to samo** (funkcja wspólna) | – |
| Fakty z rozmowy | tabela `chat_state` | `thread.metadata["facts"]` (zapis przez `store.save_thread`) | natywne metadane wątku |
| Preferencje | tool `update_preferences` | tool (bez zmian) **+ formularz-widget** `Form` → akcja `prefs.save` (bez LLM) | tool vs akcja |
| Zamówienia | tool zwraca JSON → model opisuje | tool `show_orders` streamuje widget `ListView` (klik w wiersz → akcja `order.open`) | tekst vs widget |
| Reklamacje (klient) | tool `create_claim` | **formularz-widget** `claim.create` (Select zamówienia, typ, Textarea) + karta statusu `Card` z `Badge` i osią zdarzeń | rozmowa vs formularz |
| Powiadomienia | SSE `notification` + pole w odpowiedzi | serwer **dopisuje item** do aktywnego wątku klienta, front woła `fetchUpdates()` (§6.4) | push vs poll |
| Wyszukiwanie czatów | tool `search_my_chats` (FTS5 `messages_fts`) | to samo na `ck_items_fts` (§5.1) | – |
| Pracownik: kolejka | tool + panel HTML | widget `ListView` z kolejką; przyciski „Przejmij", formularz „Zaakceptuj/Odrzuć + powód" (akcje serwerowe) | UI w widgetach zamiast własnego HTML |
| Handoffy | agent wypisuje handoff w SSE (`handoff`) | `RunHooks.on_handoff` → `workflow` task „Przekazuję do: reklamacje" | własny event vs workflow |
| Wywołania narzędzi | zwijane w UI | `workflow` + `ProgressUpdateEvent` | – |

### 5.1 Magazyn (`SqliteStore`)

Nowe tabele w tym samym `data/app.db` (tworzone przez `SCHEMA` w `db.py`, dopisane na końcu):

| Tabela | Kolumny | Uwagi |
|---|---|---|
| `ck_threads` | `id`, `user_id`, `title`, `created_at`, `status_json`, `metadata_json` | `user_id` z `context.actor`; **każda** metoda `Store` sprawdza właściciela |
| `ck_items` | `id`, `thread_id`, `seq`, `type`, `created_at`, `data_json` | `data_json` = `item.model_dump_json()` (typy: user/assistant message, widget, workflow, hidden_context…) |
| `ck_items_fts` | `text`, `thread_id` | FTS5 z tekstu wiadomości user/assistant (jak `messages_fts`) |

Paginacja `load_threads/load_thread_items` (`limit`, `after`, `order`) – kursor = `id`/`seq`.
Pracownik: `load_threads` z uprawnieniem `chats:read_all` widzi wątki klientów (osobny „ekran pracownika" z własnym kontekstem).

### 5.2 Kontekst uruchomienia

```mermaid
classDiagram
    class CkRequestContext {
        actor: Actor
        svc: Services
    }
    class AppContext {
        user, actor, chat_id
        svc, facts, notifications
        ck: AgentContext
    }
    class AgentContext {
        thread, store, request_context
        stream_widget()
        add_workflow_task()
    }
    CkRequestContext --> AppContext : respond() buduje
    AppContext --> AgentContext : pole ck
```

`respond()` buduje `AppContext` z `CkRequestContext` i wątku, a `AgentContext` trzyma w polu `ck`. Dzięki temu **istniejące narzędzia i `instructions()` działają bez zmian**, a nowe narzędzia widgetowe robią `await ctx.context.ck.stream_widget(...)`.

## 6. Widgety i akcje – szczegóły

### 6.1 Katalog widgetów

| Widget | Kto | Zawartość | Akcje |
|---|---|---|---|
| `orders_list` | klient | `ListView`: nr, data, kwota, `Badge` statusu | klik wiersza → `order.open` (serwer: karta szczegółów) |
| `order_card` | klient | `Card`: pozycje, tracking | przycisk „Zgłoś reklamację" → `claim.start` (otwiera formularz) |
| `claim_form` | klient | `Form`: `Select` zamówienia, `RadioGroup` typ (zwrot/reklamacja), `Textarea` opis | `claim.create` (serwer, `ClaimService.create`) |
| `claim_card` | klient/prac. | `Card`: id, `Badge` stanu, polska etykieta, oś zdarzeń z `claim_events` | – |
| `prefs_form` | klient | `Form`: język, ton, długość, kanał | `prefs.save` (serwer) |
| `notification` | klient | `Card` z 🔔 i treścią | – |
| `staff_queue` | prac. | `ListView` zgłoszeń `awaiting_human_review` | `claim.take` (przejmij) |
| `decision_form` | prac. | `Form`: `Textarea` powód, przyciski ✔ / ✖ | `claim.decide` (`accept`/`reject`, powód wymagany przy reject) |

### 6.2 Zasady akcji

- **Akcja serwerowa** = wywołanie metody serwisu z `Actor` z kontekstu (RBAC egzekwowany w serwisie, jak dziś). Wynik: aktualizacja widgetu (karta zmienia stan) albo nowy item.
- Payload jest **niezaufany**: `claim_id`, `order_id` zawsze weryfikowane przez serwis względem aktora; `user_id` **nigdy** nie jedzie w payloadzie.
- Po akcji można dodać `HiddenContextItem` („klient złożył reklamację R-3"), żeby model znał zdarzenie przy następnej wiadomości.
- `loadingBehavior`: `self` dla przycisków decyzji, `container` dla formularzy.

### 6.3 Akcje klienckie i narzędzia przeglądarki (**poza zakresem** – decyzja Q3, tylko opis możliwości)

- `handler="client"` + `widgets.onAction` w `setOptions` – np. „Kopiuj numer zgłoszenia".
- `ClientToolCall` – np. `set_theme`/`open_staff_tab` (model woła narzędzie wykonywane w przeglądarce, wynik wraca przez `addClientToolOutput`).
- `ClientEffectEvent` – np. odświeżenie znacznika „nowe powiadomienie" w nagłówku.

### 6.4 Powiadomienia o zmianie statusu zgłoszenia

```mermaid
sequenceDiagram
    participant E as Pracownik (ck-staff)
    participant S as ShopChatKitServer
    participant C as ClaimService
    participant DB as SQLite
    participant K as Klient (ck-chat)
    E->>S: akcja claim.decide (reject + powód)
    S->>C: transition(...)
    C->>DB: stan + event + notification (1 transakcja)
    S->>DB: ck_items: item "notification" w ostatnim wątku klienta
    loop co 5 s
        K->>K: chatkit.fetchUpdates()
    end
    K->>S: threads.get_by_id
    S-->>K: wątek z nowym itemem (widget 🔔)
```

To **ulepszenie względem obecnej wersji**: powiadomienie jest zapisane w historii (przeżywa F5) i pojawia się w trakcie czatu bez wiadomości klienta. Do zweryfikowania na żywo: czy `fetchUpdates()` rzeczywiście dociąga item dodany poza turą (patrz ryzyka).

### 6.5 Ekran startowy i inne opcje UI

`startScreen.prompts` (np. „Gdzie jest moje zamówienie?", „Chcę zwrócić produkt"), `header.title`, `history.enabled`, `locale: "pl"`, `theme`, `disclaimer`, `threadItemActions.feedback` (poza zakresem – Q3). W zakresie: `startScreen.prompts`, `header`, `history`, `locale`, `theme`, `disclaimer`.

## 7. Bezpieczeństwo

- Cookie sesji z obecnego `auth_sessions`; `api.fetch` wymusza `credentials: "include"`; brak cookie → 401 → front przekierowuje na login.
- `Store` odrzuca dostęp do cudzych wątków (`NotFoundError`), niezależnie od id podanego przez klienta.
- Uprawnienia widgetów = uprawnienia narzędzi: ekran pracownika działa tylko dla roli `employee`; akcje `claim.*` wołają serwis, który robi `Actor.require`.
- `domainKey`: na localhost stała `"local-dev"`; w produkcji wymagana allowlista domen w panelu OpenAI (poza zakresem labu).
- Brak uploadu plików (Q3: poza zakresem) → bez `AttachmentStore`.

## 8. Testy (minimalne, bez modelu)

| Plik | Co sprawdza |
|---|---|
| `test_ck_store.py` | CRUD wątków/itemów, paginacja, izolacja użytkowników, FTS |
| `test_ck_actions.py` | `claim.create`, `prefs.save`, `claim.decide` (RBAC: klient nie decyduje; e2 bez przejęcia nie rozstrzyga) |
| `test_ck_server.py` | `process()` z żądaniem `threads.list`/`threads.create` (JSON), 401 bez cookie |

Nie uruchamiamy evali; weryfikacja z modelem i w przeglądarce – po stronie użytkownika (zgodnie z AGENTS.md pytamy na końcu).

## 9. Decyzje (propozycje) i pytania otwarte

### Decyzje przyjęte (do zmiany na wniosek)

| # | Decyzja | Uzasadnienie |
|---|---|---|
| D-C1 | Tylko tryb B (własny serwer); bez `client_secret`/Agent Buildera | Agent Builder wyłączony 2026-11-30 |
| D-C2 | Własne tabele `ck_*` w tym samym `app.db`; brak `SQLiteSession` w tej wersji | czysty obraz „ChatKit store vs SQLiteSession" |
| D-C3 | Usługi, RBAC, agenci i instrukcje współdzielone; kontekst runu = `AppContext` z polem `ck` | zero duplikacji logiki |
| D-C4 | Ten sam proces FastAPI (port 9000), prefiks `/ck` | łatwe porównanie obok siebie |
| D-C5 | Auth: wspólne cookie + custom `fetch` | jedno logowanie |
| D-C6 | Fakty z rozmowy w `thread.metadata["facts"]` | natywne pole wątku |
| D-C7 | Reklamację można założyć **dwoma drogami**: rozmową (tool) i formularzem-widgetem (akcja) | pokazuje różnicę LLM vs akcja |
| D-C8 | Handoffy pokazywane jako `workflow` tasks przez `RunHooks` | ChatKit sam ich nie renderuje |
| D-C9 | Wersja `openai-chatkit` przypięta w `requirements.txt` (np. `==1.6.6`) | powtarzalność |

### Pytania otwarte (do rozstrzygnięcia – zadane interaktywnie)

| # | Pytanie | Opcje | Moja rekomendacja |
|---|---|---|---|
| Q1 | Technologia frontu | (a) web component z CDN, bez bundlera; (b) React + Vite + `@openai/chatkit-react` | (a) – spójne z obecnym frontem |
| Q2 | Gdzie żyje stan wątków | (a) osobne tabele `ck_*`; (b) adapter nad istniejącym `chats`/`messages` + `SQLiteSession` | (a) |
| Q3 | Zakres widgetów i dodatków | pełny zestaw z §6.1 / minimalny (lista zamówień, karta reklamacji, decyzja) / + załączniki, dyktowanie, feedback | do ustalenia |
| Q4 | Powiadomienia w trakcie czatu | (a) dopisanie itemu + `fetchUpdates()` co 5 s; (b) tylko przy następnej wiadomości (jak dziś) | (a) |

Odpowiedzi zostaną wpisane poniżej.

**Odpowiedzi użytkownika (2026-12-15):**

| # | Wybór | Konsekwencja |
|---|---|---|
| Q1 | Web component z CDN, bez bundlera | `ck-chat.html`/`ck-staff.html` + `js/ck-common.js`, bez Node |
| Q2 | Osobne tabele `ck_*` | potwierdzone D-C2; brak `SQLiteSession` w wersji ChatKit |
| Q3 | Klient: zamówienia + karta + formularz reklamacji; Klient: formularz preferencji; Pracownik: kolejka + przejęcie + decyzja z powodem | **poza zakresem**: załączniki, dyktowanie (`transcribe`), feedback, narzędzia klienckie (`ClientToolCall`) – sekcje §6.3 i część §6.5 to tylko opis możliwości |
| Q4 | Dopisanie itemu + `fetchUpdates()` co 5 s | potwierdzone §6.4; plan B w ryzykach, jeśli polling nie dociąga itemów |

## 10. Etapy realizacji

| # | Etap | Wynik |
|---|---|---|
| 0 | Zależność `openai-chatkit`, szkielet `chatkit_app/`, router, `ck-chat.html` ze startem | pusty czat ładuje się i woła `/ck/chatkit` |
| 1 | `SqliteStore` + tabele + testy | wątki i historia/F5 działają |
| 2 | `ShopChatKitServer.respond()` z agentami (triage, handoffy jako workflow) + instrukcje + fakty w metadanych | rozmowa tekstowa jak w wersji bazowej |
| 3 | Widgety klienta: zamówienia, karta reklamacji, formularz reklamacji, preferencje + akcje | funkcje klienta bez LLM |
| 4 | Ekran pracownika: kolejka, przejęcie, decyzja z powodem (akcje) | pętla reklamacji |
| 5 | Powiadomienia (dopisywanie itemów + `fetchUpdates`) | 🔔 w trakcie czatu |
| 6 | Wyszukiwanie czatów (`ck_items_fts`) i start screen | parytet funkcji |
| 7 | Dokument porównawczy `docs/07-porownanie-chatkit.md` (tabela + diagramy + wnioski) | wynik końcowy porównania |

## 11. Ryzyka

| Ryzyko | Wpływ | Plan B |
|---|---|---|
| `chatkit.js` ładowany z CDN OpenAI; front ChatKit może wymagać połączenia i domeny | brak działania offline | udokumentować; test na localhost |
| `fetchUpdates()` może nie dociągać itemów dodanych poza turą | brak „live" powiadomień | przy akcji klienckiej `sendCustomAction` (cykliczny „ping" zwracający nowe itemy) lub tylko Q4(b) |
| Handoffy nierenderowane przez `stream_agent_response` | brak widoczności przejść | hooki + workflow (D-C8) |
| Widgety zapisywane dopiero po `ThreadItemDoneEvent`; anulowanie strumienia nie zapisuje widgetów | niespójna historia | widgety streamować jako „done" (bez generatora) |
| Różnice dokumentacji vs kod (np. `await simple_to_agent_input`) | błędy w runtime | weryfikacja w kodzie paczki (zrobiona dla `await`); testy store/akcji |
| Rozjazd wersji `openai-chatkit` vs `openai-agents` | konflikty zależności | instalacja w venv z przypięciem + `check_env.py` |
| Dostęp do `thread.metadata` zapisywany tylko przez `save_thread` | utrata faktów | zapis faktów na końcu każdej tury w `respond()` |

## 12. Definicja ukończenia

- `/ck/chat` (klient) i `/ck/staff` (pracownik) działają obok `/chat` i `/staff`.
- Te same scenariusze co w demo bazowym: zamówienia, reklamacja (rozmową **i** formularzem), auto-review, decyzja pracownika z powodem, powiadomienie klienta w trakcie czatu, F5, wyszukiwanie wcześniejszych rozmów, zmiana preferencji.
- `pytest` zielone (42 dotychczasowe + nowe testy ck).
- `docs/07-porownanie-chatkit.md` z tabelą różnic i wnioskami.
