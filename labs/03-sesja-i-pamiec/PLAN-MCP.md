# Plan: serwer MCP dla sklepu (Lab 03)

> Status: **zaimplementowane** (przebieg i decyzje: [PROGRESS-MCP.md](PROGRESS-MCP.md); opis: [docs/08-mcp.md](docs/08-mcp.md)). Powstał 2026-12-15. Odpowiedzi na pytania otwarte: §12.2; tam, gdzie rekomendacja różni się od wyboru, tekst poniżej opisuje **wybór użytkownika**.
> Powiązane: [PLAN.md](PLAN.md), [PLAN-CHATKIT.md](PLAN-CHATKIT.md), [docs/06-rbac-i-bezpieczenstwo.md](docs/06-rbac-i-bezpieczenstwo.md) (RBAC), [docs/README.md](docs/README.md) (architektura).

## 1. Cel

Wystawić ten sam sklep (zamówienia, reklamacje, preferencje, zasady, wyszukiwanie rozmów) jako **serwer MCP**, który da się podłączyć do **Claude Code** (`claude mcp add ...`) i do innych klientów MCP (np. Agents SDK, MCP Inspector).

Zasada jak w wersji ChatKit: **te same usługi, te same reguły RBAC, inny „transport + UI"**.

| Wymaganie | Jak je rozumiem | Sekcja |
|---|---|---|
| Warianty stdio / http | dwa tryby uruchomienia tego samego serwera | §4 |
| Najprostsze logowanie pod `claude mcp` | bearer (token osobisty) jako minimum; OAuth jako wersja „prawdziwa" | §5 |
| Auth jako klient / pracownik, ekran akceptacji z sesji z cookie | OAuth: `/authorize` przekierowuje na ekran zgody, który korzysta z obecnego cookie `auth_session` | §5.3 |
| Te same narzędzia / agenci jako narzędzia | ręczne narzędzia MCP o tych samych nazwach i semantyce co narzędzia agentów + `ask_assistant` / `check_policy_rules` | §6, §7 |
| Skills / resources / elicitation | resources, prompts (= slash-komendy), elicitation (form); „skills" = tylko prompts | §8, §9 |

## 2. Ustalenia z researchu (stan na 2026-12-15)

| Fakt | Skutek dla planu |
|---|---|
| W `.venv` jest już `mcp` **2.3.0** (zależność `openai-agents` 0.27.0). Nowe API serwera to `mcp.server.MCPServer` (dawniej `FastMCP` z linii 1.x) | Nie dokładamy zależności; piszemy pod API 2.x. Przypiąć `mcp` w `requirements.txt` (powtarzalność) |
| Transport HTTP to **Streamable HTTP** (`MCPServer.streamable_http_app()`, domyślna ścieżka `/mcp`), stdio to `MCPServer.run("stdio")` | Dwa warianty z jednego kodu serwera |
| Serwer HTTP jest **resource serverem OAuth 2.1**: weryfikuje tokeny (`TokenVerifier`), nie wystawia ich. `token_verifier=` i `auth=AuthSettings(...)` zawsze razem. Brak tokenu -> 401 + `WWW-Authenticate` ze wskazaniem metadanych RFC 9728 | Zawsze piszemy `TokenVerifier`; OAuth dodatkowo wymaga własnego serwera autoryzacji (§5.3) |
| SDK ma gotowy serwer autoryzacji: `OAuthAuthorizationServerProvider` + `create_auth_routes` (`/authorize`, `/token`, `/register`, `/revoke`, metadane RFC 8414). My implementujemy tylko persystencję i **ekran zgody** | Ekran zgody z cookie to nasz kod (jedna strona + dwa endpointy) |
| Claude Code robi OAuth sam: wykrywa metadane, rejestruje się dynamicznie (DCR), PKCE, przeglądarka -> callback na `localhost`. Z `--header "Authorization: Bearer ..."` OAuth jest pomijany | Dwa niezależne warianty logowania, oba obsługuje ten sam `TokenVerifier` |
| `claude mcp add --transport http <nazwa> <url>`; stdio: `claude mcp add --transport stdio --env KEY=val <nazwa> -- <komenda>` (`--` wymagane) | Gotowe polecenia trafią do README/strony tokenów |
| Prompts MCP stają się komendami `/mcp__<serwer>__<prompt>`; resources są dostępne przez `@` | Prompts = najtańszy sposób na „gotowe workflow" w Claude Code |
| Claude Code (v2.1.287+) deklaruje elicitation w trybach **form** i **url** dla serwerów http/stdio z konfiguracji użytkownika | Elicitation jest realne do wykorzystania (§9) |
| `ctx.elicit()` i serwer-do-klienta wymagają **sesji stanowej**; `stateless_http=True` je wyłącza. Nowa rewizja protokołu (2026-07-28) ma osobny mechanizm wieloetapowy (`InputRequiredResult`) | Spike w etapie 0: co realnie negocjuje Claude Code z `mcp` 2.3.0 |
| Streamable HTTP zamontowany w Starlette/FastAPI wymaga `session_manager.run()` w **lifespanie hosta**; metadane `/.well-known/...` muszą być w **korzeniu** hosta, a nie pod prefiksem | Ryzyko przy trybie „w tym samym procesie" (§4.2, §13) |
| Narzędzia tego laba (`shop_agents/tools*.py`) to `FunctionTool` z `is_enabled` i kontekstem `AppContext`; `create_claim` dopisuje zgłoszenie do `ctx.new_claims`, a auto-review uruchamia dopiero warstwa wyżej | Most musi sam odpalić auto-review (§6.3) |
| `ClaimService.create_claim(actor, order_id, kind, reason, chat_id=None)` - `chat_id` opcjonalny | Narzędzia MCP mogą działać bez czatu |

Źródła: dokumentacja MCP Python SDK i Claude Code (Context7), kod zainstalowanego pakietu `mcp` 2.3.0, kod laba 03.

## 3. Architektura

```mermaid
flowchart LR
    subgraph Klienci
        CC["Claude Code<br/>(claude mcp add)"]
        AS["Agents SDK / Inspector<br/>(opcjonalnie)"]
        WEB["Przeglądarka<br/>(login + ekran zgody)"]
    end
    subgraph Proces[FastAPI app.py - port 9000]
        MCPH["/mcp<br/>Streamable HTTP"]
        OA["/authorize /token /register<br/>+ .well-known (OAuth)"]
        CONS["/mcp-consent<br/>ekran zgody (cookie)"]
        TOK["/mcp-tokens<br/>tokeny osobiste (cookie)"]
        EXI["/api/* i /ck/* (bez zmian)"]
    end
    STDIO["python -m shop_mcp<br/>(stdio, proces potomny)"]
    subgraph Rdzen[Wspólne - bez zmian]
        SV[services/*]
        AG[shop_agents/*]
    end
    DB[(data/app.db)]
    CC -->|"http + Bearer"| MCPH
    CC -->|"stdio + env token"| STDIO
    AS --> MCPH
    CC -->|OAuth| OA
    WEB --> CONS
    WEB --> TOK
    MCPH --> SV
    STDIO --> SV
    MCPH --> AG
    OA --> DB
    CONS --> DB
    TOK --> DB
    SV --> DB
```

**Zasady podziału:**

- `services/*`, `rbac.py`, `shop_agents/*` - **bez zmian** (współdzielone). Zgłoszenie założone przez MCP widać w `/chat`, `/ck-chat` i odwrotnie.
- Nowy pakiet `shop_mcp/` + niewielkie dopiski w `app.py` (router + montaż), `db.py` (tabele), `requirements.txt`.
- Tożsamość to zawsze `Actor(user_id, role)` odczytany **z bazy po tokenie**, nigdy z argumentów narzędzia. Rola nie jest wpisana w token (zmiana roli działa od razu).

## 4. Warianty uruchomienia: stdio i http

| Cecha | stdio | http (Streamable HTTP) |
|---|---|---|
| Kto uruchamia | Claude Code jako proces potomny | działający serwer FastAPI (`python main.py`) |
| Komenda | `claude mcp add --transport stdio --env SHOP_MCP_TOKEN=... shop -- python -m shop_mcp` | `claude mcp add --transport http shop http://localhost:9000/mcp` |
| Tożsamość | token z zmiennej środowiskowej (`SHOP_MCP_TOKEN`, Q3) | nagłówek `Authorization: Bearer` albo OAuth |
| Dostęp do danych | bezpośrednio do pliku SQLite (jak `run_chat.py`) | przez ten sam proces FastAPI |
| Elicitation / progress | tak (sesja stanowa z natury) | tak, jeśli sesja stanowa |
| OAuth | nie dotyczy (autoryzacja to sprawa HTTP) | tak |
| Zastosowanie | najprostszy start na jednej maszynie | wiele klientów, zdalnie, wymóg „prawdziwego" logowania |

### 4.1 Wspólny kod

`build_mcp_server(svc, reviewer, ...) -> MCPServer` składa narzędzia, resources i prompts. stdio i http różnią się tylko tym, **skąd bierze się tożsamość** (`AccessToken` z middleware HTTP vs token z env).

### 4.2 Gdzie działa http (do decyzji Q1)

| Opcja | Plusy | Minusy |
|---|---|---|
| (a) Ten sam proces (port 9000) | jedno uruchomienie; ekran zgody i cookie na tym samym hoście i porcie; wspólny `Services` | trzeba podpiąć lifespan menedżera sesji do `create_app()`, a trasy `.well-known` i `/authorize` wpiąć w korzeń (nie `Mount` pod prefiks); `reload` restartuje sesje MCP |
| (b) Osobny proces (np. port 8103, jak konwencja `ORDERS_MCP_URL=8102`) | izolacja, czysty lifespan, niezależny restart | dwa procesy; ekran zgody nadal musi być w aplikacji sklepu (cookie), więc i tak potrzebny link między nimi; SQLite z dwóch procesów (WAL już włączony) |

## 5. Logowanie (uwierzytelnianie w MCP)

### 5.1 Warianty

| Wariant | Jak działa | Wysiłek | Co dostajemy |
|---|---|---|---|
| **A. Token osobisty (PAT) w nagłówku** | zalogowany (cookie) użytkownik wchodzi na `/mcp-tokens.html`, klika „Utwórz token", kopiuje gotowe polecenie `claude mcp add ... --header "Authorization: Bearer shp_..."` | mały | działa od ręki; ten sam token można dać do stdio (env) |
| **B. OAuth 2.1 (auth. code + PKCE + DCR)** | `claude mcp add` bez nagłówka; w Claude Code `/mcp` -> „Authenticate"; przeglądarka otwiera `/authorize` -> **ekran zgody** (cookie) -> redirect na callback Claude Code | średni (własny AS na `OAuthAuthorizationServerProvider`) | dokładnie scenariusz „klient/pracownik akceptuje dostęp z sesji z cookie" |
| C. Nagłówek `X-User-Id` / parametr w URL | - | - | **odrzucone**: tożsamość od klienta, do podszywania się trywialna |
| D. Przekazanie cookie sesji jako bearera | - | - | **odrzucone**: cookie jest dla przeglądarki; MCP wymaga tokenów wystawionych dla tego serwera (zakaz „token passthrough") |

Decyzja (Q2): **A jako etap 1** (działa szybko, pozwala przetestować resztę), **B jako etap 7**; oba korzystają z jednego `TokenVerifier` i jednej tabeli tokenów.

### 5.2 Wspólny model tokenów

| Element | Opis |
|---|---|
| Tabela `mcp_tokens` | `token_hash` (SHA-256, token nigdy w jawnym tekście), `user_id`, `kind` (`pat`/`oauth`), `client_id` (dla OAuth), `scopes`, `name`, `created_at`, `expires_at`, `revoked_at`, `last_used_at` |
| Format | `shp_<32 bajty urlsafe>`; w UI widoczny tylko raz przy tworzeniu + prefiks na liście |
| `TokenVerifier.verify_token()` | hash -> wiersz -> sprawdza wygaśnięcie/unieważnienie -> `AccessToken(client_id, scopes, expires_at, resource=URL serwera)` |
| Tożsamość w narzędziu | `get_access_token()` -> `user_id` -> `UserService.get_user()` -> `Actor` (jak `get_actor` w `deps.py`) |
| Okno ważności | PAT: **24 godziny** (Q11); OAuth: access ~1 h + refresh |
| Zakres | jeden: `shop` (Q9); uprawnienia wynikają z roli, nie z zakresu |
| Unieważnianie | strona `/mcp-tokens.html` (lista, „Unieważnij"); `last_used_at` aktualizowany przy użyciu |
| `validate_token_resource=True` | token musi być wystawiony dla `.../mcp` tego serwera |

### 5.3 OAuth z ekranem zgody opartym o cookie

```mermaid
sequenceDiagram
    participant CC as Claude Code
    participant MCP as /mcp (resource server)
    participant AS as /authorize, /token, /register
    participant B as Przeglądarka
    participant C as /mcp-consent (cookie)
    CC->>MCP: POST /mcp (bez tokenu)
    MCP-->>CC: 401 + WWW-Authenticate (metadane RFC 9728)
    CC->>AS: GET .well-known (RFC 8414) + POST /register (DCR)
    CC->>B: otwiera /authorize?client_id&code_challenge&redirect_uri&state
    B->>AS: GET /authorize
    AS-->>B: 302 -> /mcp-consent?req=ID
    B->>C: GET /mcp-consent (cookie auth_session)
    alt brak sesji
        C-->>B: 302 -> login.html?next=/mcp-consent?req=ID
    end
    C-->>B: ekran: "Claude Code prosi o dostęp jako Anna Kowalska (klient)" [Zezwól] [Odmów]
    B->>C: POST zgoda (CSRF token)
    C->>AS: kod autoryzacyjny powiązany z user_id
    C-->>B: 302 -> redirect_uri?code&state
    B->>CC: callback localhost
    CC->>AS: POST /token (code + code_verifier)
    AS-->>CC: access_token (+ refresh)
    CC->>MCP: POST /mcp + Authorization: Bearer
```

Szczegóły ekranu zgody:

| Element | Decyzja robocza |
|---|---|
| Kto jest zalogowany | z cookie `auth_session` (to samo logowanie co `/login.html`) |
| Co widzi użytkownik | nazwa aplikacji klienckiej (`client_name` z DCR), konto, rola, lista uprawnień (z `ROLE_PERMISSIONS`), czas ważności |
| Zgoda | formularz `POST` z jednorazowym tokenem CSRF (cookie ma `samesite=lax`, ale zgoda to akcja wrażliwa) |
| Odmowa | redirect z `error=access_denied` |
| Powiązanie | kod i tokeny są zapisane z `user_id` zalogowanego, **nie** z parametrów żądania |
| Zmiana konta | link „To nie ja - zaloguj jako inny użytkownik" (wylogowanie + powrót do zgody) |
| Redirect URI | tylko `http://localhost:*/callback` i `http://127.0.0.1:*/callback` (do potwierdzenia w spike) |

> Uwaga: logowanie w labie jest **bez hasła** ([docs/06](docs/06-rbac-i-bezpieczenstwo.md)), więc ekran zgody pokazuje tylko „kim jesteś w sesji", a nie realnie weryfikuje tożsamość. To model szkoleniowy - w produkcji ekran zgody stoi za prawdziwym logowaniem.

## 6. Narzędzia MCP (te same co w agentach)

### 6.1 Katalog (z `shop_agents/tools*.py`)

| Narzędzie | Dla kogo | Uprawnienie | Uwagi |
|---|---|---|---|
| `get_user_orders`, `get_order`, `get_tracking` | klient | `orders:read_own` | tylko odczyt |
| `search_rules` | wszyscy | - | zasady sklepu (FAQ) |
| `get_user_claims`, `get_claim_status` | klient | `claims:read_own` | tylko odczyt |
| `create_claim` | klient | `claims:create_own` | **zapis**; uruchamia auto-review w tle (§6.3) |
| `update_preferences` | wszyscy | `prefs:write_own` | **zapis** |
| `search_my_chats` | wszyscy | `chats:read_own` | historia webowa (`messages_fts`, Q10) |
| `list_claims_queue`, `get_claim`, `get_customer_orders`, `search_chats` | pracownik | `claims:read_all` / `orders:read_all` / `chats:read_all` | tylko odczyt |
| `take_claim` | pracownik | `claims:review` | **zapis** |
| `decide_claim` | pracownik | `claims:review` | **zapis, skutek finansowy** (accept = zwrot pieniędzy) |

Pomijane w MCP: `remember_order/claim/issue/note` (fakty dotyczą kontekstu czatu, nie MCP).
Adnotacje MCP (`readOnlyHint`, `destructiveHint`, `idempotentHint`) ustawiamy zgodnie z tabelą - Claude Code używa ich przy pytaniu o zgodę na wywołanie.

### 6.2 Sposób wystawienia: ręczne narzędzia MCP (Q4)

| Sposób | Jak | Plusy | Minusy |
|---|---|---|---|
| **T1. Ręczne narzędzia MCP (wybrane)** | `@mcp.tool()` w `shop_mcp/` wołające serwisy z `Actor` | czytelne, w pełni pod kontrolą, łatwe elicitation, adnotacje per narzędzie | duplikacja opisów i schematów względem `shop_agents/tools*.py` |
| T2. Most z `function_tool` (odrzucone) | pętla po `FunctionTool` -> narzędzie MCP | zero duplikacji | filtr listy per użytkownik, sztuczny `AppContext`, trudniejsze elicitation |

Jak ograniczyć koszt duplikacji:

- **Nazwy i semantyka identyczne** jak w narzędziach agentów (`get_order`, `create_claim`, `decide_claim`...), żeby dokumentacja i testy były wspólne.
- **Logika wyłącznie w serwisach** (`services/*`); narzędzie MCP to cienka warstwa: tożsamość -> wywołanie serwisu -> wynik.
- **Test spójności** (`test_mcp_parity.py`): każde narzędzie MCP ma odpowiednik w agentach (ta sama nazwa i te same parametry), a wyjątki są wypisane jawnie.
- Widoczność per rola: narzędzie rejestrowane razem z wymaganym uprawnieniem; `list_tools` zwraca tylko te, które rola może wywołać (do potwierdzenia w spike, etap 0). Poziom 2 (serwisy) i tak odrzuci wywołanie bez uprawnień.

### 6.3 Kontekst wywołania

```mermaid
flowchart LR
    T[Bearer / env token] --> V[TokenVerifier] --> U[user_id]
    U --> A[Actor + profil z UserService]
    A --> F["narzędzie MCP (shop_mcp/)"]
    F --> S[services/* + RBAC poziom 2]
    F --> AU["mcp_audit (narzędzie, user_id, czas)"]
    F -->|"create_claim"| R["run_auto_review w tle<br/>(jak ShopChatKitServer.schedule_review)"]
```

- `Actor` budowany **na każde wywołanie** (tożsamość z tokenu, nie z argumentów); `AppContext` tylko dla narzędzi agentowych (§7).
- `create_claim` przez MCP musi tak jak w `app.py` / `ShopChatKitServer` odpalić `run_auto_review` w tle (potrzebny `reviewer` z `deps.get_reviewer`).
- Każde wywołanie trafia do `mcp_audit` (nazwa narzędzia, `user_id`, czas, wynik ok/błąd; bez argumentów i tokenów).
- Błędy domenowe (`ClaimError`, `PermissionDenied`) -> wynik narzędzia z `isError` i czytelnym komunikatem po polsku (jak `_call` -> `{"error": ...}`).
- RBAC poziom 1 (`is_enabled`) ukrywa narzędzia; poziom 2 (serwisy) zabezpiecza - tak samo jak w REST i ChatKit.

## 7. Agenci jako narzędzia (Q5, Q10)

| Narzędzie | Co robi | Uwagi |
|---|---|---|
| `ask_assistant(message, conversation_id?)` | uruchamia agenta zależnie od roli (klient: `triage` z handoffami; pracownik: `staff`) przez istniejący `AgentRunner`, z trwałą `SQLiteSession` | zwraca `reply` + `conversation_id`; czat zapisany w `chats` (Q10), więc widać go w `/chat`; `prepare_context` / `finish_turn` z `shop_agents/turn.py` bez zmian |
| `check_policy_rules(question)` | agent `faq` jako narzędzie (`as_tool`) | nie wymaga zapisu; najtańszy kandydat |

Poza zakresem (Q5): `ask_orders_agent`, `ask_claims_agent`.

Postęp: `ctx.report_progress(...)` z nazwami wywołanych narzędzi i handoffów (odpowiednik `tool_called` / `handoff` z SSE).

Ryzyka tej warstwy:

| Ryzyko | Plan |
|---|---|
| Podwójny LLM (Claude Code + model agenta) = koszt i opóźnienie | opis narzędzia zachęca do używania go tylko do pytań w języku naturalnym; limit `max_turns`, timeout jak `CHAT_TIMEOUT_SECONDS` (60 s) |
| Domyślny timeout narzędzia po stronie klienta | `report_progress` utrzymuje połączenie; do sprawdzenia w spike |
| Wymaga `OPENAI_API_KEY` także po stronie serwera MCP | tryb stdio też; udokumentować |
| Agent sam może wołać `decide_claim` | bez zmian: wymaga jawnej decyzji pracownika w rozmowie (jak dziś); dodatkowo elicitation (§9) |

## 8. Resources, prompts i „skills"

### 8.1 Resources (w zakresie, Q8)

| URI | Zawartość | Kto |
|---|---|---|
| `shop://rules` | zasady sklepu (z `FaqService`) | wszyscy |
| `shop://me` | profil i preferencje | wszyscy |
| `shop://me/orders` | zamówienia klienta | klient |
| `shop://claims/{claim_id}` (szablon) | szczegóły zgłoszenia z historią | klient (własne), pracownik (wszystkie) |
| `shop://staff/queue` | kolejka `awaiting_human_review` | pracownik |

Resources respektują RBAC tak samo jak narzędzia (lista zależy od roli).

### 8.2 Prompts = slash-komendy w Claude Code

| Prompt | Komenda | Co robi |
|---|---|---|
| `zglos_zwrot(order_id, powod)` | `/mcp__shop__zglos_zwrot` | prowadzi przez zgłoszenie zwrotu (sprawdź zamówienie -> zasady -> `create_claim`) |
| `status_zgloszen` | `/mcp__shop__status_zgloszen` | podsumowanie zgłoszeń klienta |
| `przeglad_kolejki` | `/mcp__shop__przeglad_kolejki` | pracownik: kolejka + rekomendacje review |

### 8.3 „Skills" (Q7: tylko prompts)

MCP **nie ma** prymitywu „skill". Wybór: **prompts MCP** z §8.2 (żyją na serwerze, widoczne jako komendy).
Poza zakresem (tylko opis możliwości): skill Claude Code w repo (`.claude/skills/...`) lub plugin z `.mcp.json` + skill - instrukcja po stronie klienta, łatwa do rozdania uczestnikom kursu.

## 9. Elicitation (Q6: tryb form)

| Zastosowanie | Tryb | Zachowanie |
|---|---|---|
| `decide_claim(accept)` | form | „Zaakceptować zwrot R-3 (149 zł)? Zwrot pieniędzy uruchomi się automatycznie." -> potwierdź / anuluj |
| `decide_claim(reject)` bez powodu | form | pole `reason` (wymagane) |
| `create_claim` z brakami | form | brakujące `order_id` / `kind` / `reason` |

Poza zakresem (Q6): tryb **url** (step-up: link do ekranu zatwierdzenia w przeglądarce z cookie).

Zasady: elicitation **zawsze z bezpieczną degradacją** - gdy klient nie zadeklarował możliwości albo sesja jest bezstanowa, narzędzie zwraca zwykły błąd/prośbę o brakujące argumenty zamiast zawieść. Ręczne narzędzia (Q4) upraszczają to: `ctx.elicit()` wywoływane wprost w funkcji narzędzia.

## 10. Układ plików

```text
labs/03-sesja-i-pamiec/
├── shop_mcp/                     # NOWE
│   ├── __init__.py
│   ├── __main__.py               # python -m shop_mcp  (stdio)
│   ├── server.py                 # build_mcp_server(...): składa narzędzia, resources, prompts
│   ├── tools.py                  # ręczne narzędzia MCP (klient + pracownik), adnotacje, elicitation
│   ├── identity.py               # AccessToken / env token -> Actor
│   ├── agent_tool.py             # ask_assistant, check_policy_rules
│   ├── resources.py
│   ├── prompts.py
│   ├── audit.py                  # zapis wywołań do mcp_audit
│   ├── tokens.py                 # TokenService: PAT + tokeny OAuth (hash, wygaśnięcie, unieważnianie)
│   ├── oauth.py                  # ShopAuthProvider(OAuthAuthorizationServerProvider)   [etap 2]
│   └── router.py                 # /mcp-consent, /mcp-tokens (API) + montaż /mcp
├── public/
│   ├── mcp-tokens.html           # NOWE: lista/tworzenie/unieważnianie tokenów + gotowe polecenia
│   ├── mcp-consent.html          # NOWE: ekran zgody OAuth                              [etap 2]
│   └── js/mcp-app.js             # NOWE
├── mcp_client_demo.py            # NOWE: demo klienta Agents SDK (MCPServerStreamableHttp + token)
└── tests/test_mcp_*.py           # NOWE: tokeny, narzędzia, tożsamość, audyt, OAuth (bez modelu)
```

`mcp_client_demo.py` jest skryptem laba, więc stosuje konwencje z [AGENTS.md](../../AGENTS.md): shebang, `load_dotenv()`, `OPENAI_MODEL` z env, na końcu zakomentowany wydruk logów rozmowy (komentarz po polsku). Token i URL z env (nowe zmienne w `.env.example`).

Zmiany w istniejących plikach (minimalne): `app.py` (router + lifespan MCP + trasy `/mcp`, `.well-known`, `/authorize` w korzeniu, przed montażem `StaticFiles`), `db.py` (tabele `mcp_*`), `requirements.txt` (`mcp` przypięte), `.env.example` (`MCP_PUBLIC_URL`, `SHOP_MCP_TOKEN`, URL demo), `login-app.js` (obsługa `?next=`), `docs/README.md` (link do nowego dokumentu).

### Nowe tabele (dopisane na końcu `SCHEMA` w `db.py`)

| Tabela | Kolumny | Etap |
|---|---|---|
| `mcp_tokens` | `token_hash`, `user_id`, `kind`, `client_id`, `scopes`, `name`, `created_at`, `expires_at`, `revoked_at`, `last_used_at` | 1 |
| `mcp_oauth_clients` | `client_id`, `client_info_json` (wynik DCR), `created_at` | 7 |
| `mcp_oauth_requests` | `req_id`, `client_id`, `params_json` (PKCE, redirect_uri, state, scopes), `expires_at` | 7 |
| `mcp_oauth_codes` | `code_hash`, `client_id`, `user_id`, `code_challenge`, `redirect_uri`, `scopes`, `expires_at`, `used_at` | 7 |
| `mcp_audit` | `id`, `user_id`, `tool`, `ok`, `created_at` (bez argumentów i tokenów) | 2 |


## 11. Bezpieczeństwo

| Temat | Reguła |
|---|---|
| Tożsamość | wyłącznie z tokenu (HTTP) lub tokenu w env (stdio); nigdy z argumentów narzędzia ani nagłówków typu `X-User-Id` |
| Tokeny | tylko hash w bazie; wygasają; można je unieważnić; `last_used_at` |
| Odbiorca tokenu | `validate_token_resource=True` (token dla `/mcp` tego serwera); brak „token passthrough" |
| Ekran zgody | wymaga cookie; CSRF; kod i token wiązane z `user_id` z sesji; PKCE obowiązkowe; kod jednorazowy i krótkotrwały |
| Redirect URI | allowlista loopback; dokładne dopasowanie z DCR |
| DNS rebinding / Origin | `TransportSecuritySettings` (dozwolone hosty `localhost`/`127.0.0.1`); serwer nasłuchuje na `127.0.0.1` |
| Skutki finansowe | `decide_claim` wymaga przejęcia zgłoszenia (jak dziś) + elicitation; adnotacja `destructiveHint` |
| Dane w logach | nie logujemy tokenów ani pełnych argumentów; audyt (`mcp_audit`) tylko nazwa narzędzia + `user_id` + czas + ok/błąd (Q8) |
| Ograniczenia labu | logowanie bez hasła; HTTP bez TLS na localhost; SQLite z kilku procesów (WAL) - opisać w dokumentacji |

## 12. Decyzje i pytania otwarte

### 12.1 Pytania (zadawane interaktywnie)

| # | Pytanie | Opcje | Rekomendacja |
|---|---|---|---|
| Q1 | Gdzie działa wariant http | (a) ten sam proces FastAPI na 9000; (b) osobny proces na własnym porcie | (a) |
| Q2 | Które logowanie | (a) tylko token osobisty (bearer); (b) token osobisty najpierw, potem OAuth z ekranem zgody; (c) tylko OAuth | (b) |
| Q3 | Tożsamość w stdio | (a) token w `SHOP_MCP_TOKEN`; (b) flaga `--user ID` jak w `run_chat.py` (zaufanie lokalne, bez tokenu) | (a) |
| Q4 | Jak wystawić narzędzia | (a) most `function_tool` -> MCP; (b) ręczne narzędzia MCP | (a) |
| Q5 | Agenci jako narzędzia | (a) `ask_assistant` + `check_policy_rules`; (b) tylko `ask_assistant`; (c) też specjaliści; (d) bez agentów | (a) |
| Q6 | Elicitation | (a) potwierdzenie `decide_claim` + formularz `create_claim`; (b) plus tryb url (step-up w przeglądarce); (c) pominąć | (a), url jako opcja |
| Q7 | „Skills" | (a) tylko prompts MCP; (b) prompts + skill/plugin Claude Code w repo; (c) pominąć | (b) |
| Q8 | Resources i dodatki | wybór z listy: resources z §8.1, demo klienta Agents SDK, audyt wywołań | do ustalenia |
| Q9 | Zakresy (scopes) OAuth/PAT | (a) jeden zakres `shop`, uprawnienia z roli; (b) osobne `shop:read` / `shop:write` (zgoda tylko do odczytu) | do ustalenia |
| Q10 | Wątki dla `search_my_chats` / `ask_assistant` | (a) historia webowa (`chats` + `SQLiteSession`); (b) wątki ChatKit (`ck_*`) | (a) |

### 12.2 Odpowiedzi użytkownika (2026-12-15)

| # | Wybór | Konsekwencja |
|---|---|---|
| Q1 | Ten sam proces (9000) | `/mcp`, `/authorize`, `.well-known` i ekran zgody w `app.py`; lifespan MCP podpięty do `create_app()` |
| Q2 | Token osobisty, potem OAuth | etap 1 = PAT (bearer), etap 7 = OAuth z ekranem zgody z cookie; jeden `TokenVerifier` |
| Q3 | Token w `SHOP_MCP_TOKEN` | stdio używa tego samego PAT i tej samej weryfikacji co http |
| Q4 | **Ręczne narzędzia MCP** (wbrew rekomendacji) | piszemy wrappery `@mcp.tool()` wołające serwisy; opisy i schematy utrzymujemy w `shop_mcp/` (§6.2). Zniknęło ryzyko filtrowania listy przez most; lista per rola nadal wymaga spike'a |
| Q5 | `ask_assistant` + `check_policy_rules` | §7 w całości; specjaliści poza zakresem |
| Q6 | Potwierdzenia i formularz (form mode) | §9 bez trybu url (step-up w przeglądarce poza zakresem) |
| Q7 | Tylko prompts MCP | brak skilla/pluginu Claude Code; §8.3 = opis możliwości |
| Q8 | Resources, demo klienta Agents SDK, audyt wywołań | dochodzą: `resources.py`, skrypt demo, tabela `mcp_audit`. **Zakresy `shop:read`/`shop:write` nie wybrane** -> jeden zakres `shop` (Q9) |
| Q9 | (wynik Q8) jeden zakres `shop`, uprawnienia z roli | token tylko-do-odczytu poza zakresem |
| Q10 | Historia webowa (`chats` + `SQLiteSession`) | `ask_assistant` zapisuje w `chats`; `search_my_chats` bez zmian |
| Q11 | PAT ważny 24 godziny | krótkie życie tokenu; strona tokenów pokazuje czas wygaśnięcia i polecenie odnowienia |

### 12.3 Decyzje robocze (zmienne na wniosek)

| # | Decyzja | Uzasadnienie |
|---|---|---|
| D-M1 | Jeden kod serwera (`build_mcp_server`) dla stdio i http | jedno źródło prawdy o narzędziach |
| D-M2 | `mcp` 2.x (`MCPServer`), wersja przypięta w `requirements.txt` | już w `.venv`; nowe API |
| D-M3 | Tożsamość tylko z tokenu; rola z bazy per wywołanie | zmiana roli działa od razu; brak podszywania |
| D-M4 | RBAC bez zmian: `is_enabled` (poziom 1) + serwisy (poziom 2) | te same reguły co REST i ChatKit |
| D-M5 | Narzędzia zapisu mają adnotacje MCP i bezpieczną degradację elicitation | Claude Code używa ich do pytania o zgodę |
| D-M6 | Testy bez modelu i sieci; weryfikacja z modelem i Claude Code po stronie użytkownika | zgodnie z AGENTS.md pytamy na końcu |
| D-M7 | Ręczne narzędzia MCP + test spójności z narzędziami agentów | wybór Q4; ogranicza ryzyko rozjazdu |
| D-M8 | Zakres OAuth/PAT: jeden `shop` | Q9 (zakresy odczyt/zapis nie wybrane) |
| D-M9 | Rozmowy `ask_assistant` w historii webowej (`chats`) | Q10 |

## 13. Etapy realizacji

| # | Etap | Wynik |
|---|---|---|
| 0 | **Spike** (bez kodu produkcyjnego): `MCPServer` + `streamable_http_app` w FastAPI (lifespan, `.well-known` i `/mcp` w korzeniu przed `StaticFiles`); co negocjuje Claude Code (elicitation form, sesja stanowa); lista narzędzi per rola | notatka w PROGRESS-MCP.md, korekta planu |
| 1 | `tokens.py` + tabela `mcp_tokens` (PAT 24 h) + `ShopTokenVerifier` + strona `/mcp-tokens.html` (z gotowym poleceniem `claude mcp add`) + testy | tokeny osobiste, unieważnianie |
| 2 | `tools.py` + `identity.py` + `audit.py`: ręczne narzędzia klienta i pracownika, auto-review po `create_claim`, adnotacje, audyt, test spójności | `claude mcp add ... --header` działa, lista narzędzi zależy od roli |
| 3 | stdio (`python -m shop_mcp`) z tokenem w `SHOP_MCP_TOKEN` | ten sam serwer w trybie stdio |
| 4 | `ask_assistant` + `check_policy_rules` (postęp przez `report_progress`) | agenci jako narzędzia |
| 5 | Elicitation (form): `decide_claim`, `create_claim` (+ degradacja) | potwierdzenia w Claude Code |
| 6 | Resources + prompts | `@shop://...` i `/mcp__shop__...` |
| 7 | **OAuth**: `ShopAuthProvider`, `/mcp-consent` (cookie, CSRF, `?next=` w loginie), DCR, PKCE, refresh | `claude mcp add` bez nagłówka + „Authenticate" |
| 8 | `mcp_client_demo.py` (Agents SDK jako klient tego samego serwera) | ten sam serwer dla Claude Code i Agents SDK |
| 9 | Dokumentacja `docs/08-mcp.md` (diagramy, polecenia `claude mcp add`, tabela stdio vs http, wnioski) | wynik końcowy |

## 14. Testy (bez modelu i sieci)

| Plik | Co sprawdza |
|---|---|
| `test_mcp_tokens.py` | tworzenie, hash, wygasanie, unieważnianie, `last_used_at`, izolacja użytkowników |
| `test_mcp_tools.py` | klient nie widzi `decide_claim`/`take_claim`; pracownik nie widzi `create_claim`; błędy domenowe -> `isError`; `create_claim` planuje auto-review; elicitation: zgoda/odmowa/brak wsparcia klienta |
| `test_mcp_parity.py` | każde narzędzie MCP ma odpowiednik w narzędziach agentów (nazwa i parametry), wyjątki wypisane jawnie |
| `test_mcp_audit.py` | wpis w `mcp_audit` bez argumentów i tokenów; ok/błąd |
| `test_mcp_resources.py` | lista i treść resources zależne od roli; cudze zgłoszenie = nie znaleziono |
| `test_mcp_identity.py` | brak/zły token -> 401; rola z bazy (zmiana roli widoczna od razu); argumenty nie nadpisują tożsamości |
| `test_mcp_oauth.py` | DCR -> `/authorize` -> zgoda z cookie -> `/token` (PKCE); brak cookie -> przekierowanie na login; odmowa; powtórne użycie kodu odrzucone |
| `test_mcp_stdio.py` | uruchomienie procesu z tokenem w env, `list_tools` |

Klient testowy: wbudowany klient w pamięci z `mcp` (bez sieci) + `httpx` dla tras HTTP. Przegląd ręczny: `claude mcp add`, `/mcp`, MCP Inspector.

## 15. Ryzyka

| Ryzyko | Wpływ | Plan B |
|---|---|---|
| Elicitation niedostępne w sesji bezstanowej / zależy od rewizji protokołu | brak potwierdzeń | sesja stanowa; degradacja do zwykłego błędu; potwierdzenie w treści narzędzia |
| Montaż MCP w FastAPI (lifespan, `.well-known` w korzeniu, kolejność z `StaticFiles` na `/`) | 404 na metadanych, brak OAuth | osobny proces (Q1b) lub kopiowanie tras MCP do routera głównego |
| Filtr listy narzędzi/resources per rola w `MCPServer` (jedna instancja, wielu użytkowników) | wszystkie narzędzia widoczne dla każdego (nadal chroni poziom 2) | niskopoziomowy `on_list_tools` albo osobna instancja serwera per rola |
| Rozjazd ręcznych narzędzi MCP z narzędziami agentów (wybór Q4) | niespójne opisy/parametry | `test_mcp_parity.py`, wspólna logika w serwisach |
| PAT ważny 24 h | częste odnawianie w `claude mcp` | strona tokenów pokazuje wygaśnięcie i gotowe polecenie; OAuth (etap 7) odnawia sam |
| Zmiany API `mcp` 2.x (młoda linia) | błędy runtime | przypięta wersja, testy, weryfikacja w kodzie paczki |
| OAuth: różnice w zachowaniu Claude Code (port callbacku, DCR) | logowanie nie działa | tryb A (PAT) jako zawsze dostępna ścieżka; `--callback-port`, `--client-id` |
| `reload` uvicorn zrywa sesje MCP w trakcie pracy | rozłączenia klienta | `/mcp` ponownie po restarcie; w stdio brak problemu |
| Logowanie bez hasła | ekran zgody nie weryfikuje tożsamości | jasna adnotacja w UI i dokumentacji |
| Agent-jako-narzędzie przekracza timeout klienta | błąd narzędzia | `report_progress`, limit tur, krótszy timeout po stronie serwera |

## 16. Definicja ukończenia

- `claude mcp add --transport http shop http://localhost:9000/mcp --header "Authorization: Bearer ..."` oraz wariant stdio działają; lista narzędzi zależy od roli (klient vs pracownik).
- Scenariusze przez MCP: zamówienia, założenie reklamacji (z auto-review), decyzja pracownika (z potwierdzeniem), zasady sklepu, `ask_assistant`, resources (`@shop://...`) i prompts (`/mcp__shop__...`).
- OAuth: `claude mcp add` bez nagłówka -> „Authenticate" -> ekran zgody z sesji cookie -> działające narzędzia.
- `mcp_client_demo.py` łączy się z tym samym serwerem przez Agents SDK.
- Każde wywołanie narzędzia widoczne w `mcp_audit`.
- `pytest` zielone (dotychczasowe testy + nowe `test_mcp_*`).
- `docs/08-mcp.md` z poleceniami, diagramami i tabelą różnic (stdio/http, PAT/OAuth, narzędzia vs agent-narzędzie).
