# 03. Agenci i narzędzia

## Topologia

Klient zawsze zaczyna od `triage` (nowa tura = nowy start, historia z sesji daje kontekst). Pracownik rozmawia
z osobnym agentem `staff`. Agent `reviewer` nie rozmawia z nikim: działa w grafie reklamacji.

```mermaid
flowchart TB
    subgraph Klient[rola customer]
        T[triage]
        O[orders]
        C[claims]
        F[faq]
        T -->|handoff| O
        T -->|handoff| C
        T -->|as_tool<br/>check_policy_rules| F
    end
    subgraph Pracownik[rola employee]
        S[staff]
    end
    subgraph Graf[tło]
        R[reviewer<br/>output_type = ReviewRecommendation]
    end
    CTX[(AppContext<br/>jedna instancja na turę)]
    T -.-> CTX
    O -.-> CTX
    C -.-> CTX
    F -.-> CTX
    S -.-> CTX
```

| Mechanizm | Gdzie | Dlaczego |
|---|---|---|
| **handoff** | `triage` -> `orders`, `claims` | specjalista przejmuje rozmowę i sam pisze odpowiedź |
| **agent jako narzędzie** | `triage` -> `faq` (`check_policy_rules`) | tylko sprawdzenie zasad, odpowiedź pisze triage |
| **osobny punkt wejścia** | `staff` | inny zestaw narzędzi i prompt dla roli pracownika |
| **wyjście strukturalne** | `reviewer` | rekomendacja `accept / reject / unclear` + uzasadnienie + flagi |

Wybór agenta wejściowego: `entry_agent(ctx)` w `runner.py` (`employee` -> `staff`, reszta -> `triage`).
Agenci są budowani na każdą turę (`make_triage()` itd.), bo handoffy trzymają referencje do instancji.

## Agenci i ich narzędzia

| Agent | Narzędzia domenowe | Narzędzia wspólne |
|---|---|---|
| `triage` | `check_policy_rules` (= `faq`), handoffy | wszystkie wspólne |
| `orders` | `get_user_orders`, `get_order`, `get_tracking` | wszystkie wspólne |
| `claims` | `create_claim`, `get_user_claims`, `get_claim_status` | wszystkie wspólne |
| `faq` | `search_rules` | brak (nie rozmawia z użytkownikiem) |
| `staff` | `list_claims_queue`, `get_claim`, `take_claim`, `decide_claim`, `get_customer_orders`, `search_chats` | wspólne bez `search_my_chats` |
| `reviewer` | brak | brak |

Narzędzia wspólne (`COMMON_TOOLS`): `update_preferences`, `remember_order`, `remember_claim`, `remember_issue`,
`remember_note`, `search_my_chats`.

## Narzędzia a uprawnienia

Każde narzędzie z ograniczeniem ma `is_enabled=requires("<uprawnienie>")` - model **nie widzi** narzędzia,
którego rola nie ma.

| Narzędzie | Uprawnienie |
|---|---|
| `get_user_orders`, `get_order`, `get_tracking` | `orders:read_own` |
| `get_user_claims`, `get_claim_status` | `claims:read_own` |
| `create_claim` | `claims:create_own` |
| `search_my_chats` | `chats:read_own` |
| `list_claims_queue`, `get_claim` | `claims:read_all` |
| `take_claim`, `decide_claim` | `claims:review` |
| `get_customer_orders` | `orders:read_all` |
| `search_chats` | `chats:read_all` |
| `search_rules`, `update_preferences`, `remember_*` | bez ograniczeń |

Wspólny wrapper `_call()` w `tools.py` zapisuje nazwę wywołanego narzędzia w `ctx.calls` (logi, testy)
i zamienia `ClaimError`, `PermissionDenied`, `ValueError` na `{"error": "..."}`.

## AppContext: co widzą narzędzia, a czego model nie widzi

```python
@dataclass
class AppContext:
    user: dict                  # konto + lang/tone/verbosity/notify_channel (zmienne w trakcie tury)
    actor: Actor                # user_id + rola (z cookie)
    chat_id: str
    svc: Services               # serwisy
    facts: ConversationFacts    # współdzielony stan rozmowy
    notifications: list[dict]   # niedoręczone zmiany statusów zgłoszeń
    new_claims: list[str]       # zgłoszenia z tej tury -> auto-review w tle
    calls: list[str]            # nazwy wywołanych narzędzi
```

Model nie dostaje kontekstu w żadnej formie bezpośrednio. Widzi tylko **instrukcje** (zbudowane z kontekstu) i **wyniki
narzędzi**. Kontekst jest przekazywany dalej przez handoffy i przez `Agent.as_tool` (SDK używa `context.context`),
więc `facts` jest jednym obiektem dla wszystkich agentów w turze.

## Instrukcje dynamiczne

`instructions(base, extra="", notify=True)` zwraca funkcję `(ctx, agent) -> str`. SDK woła ją przy **każdym**
wywołaniu modelu, więc zmiana preferencji w trakcie tury działa od następnego kroku.

```mermaid
flowchart TB
    N["1. Powiadomienia (jeśli notify i są)<br/>'WAŻNE - zanim odpowiesz, poinformuj o...'"]
    B["2. Treść bazowa agenta (prompt)"]
    U["3. Rozmówca: imię, rola"]
    P["4. Preferencje: język, ton, długość, kanał"]
    F["5. Fakty z rozmowy (jeśli są)"]
    H["6. Wskazówka: zapamiętuj remember_*"]
    E["7. extra (np. dopisek dla specjalisty po handoffie)"]
    N --> B --> U --> P --> F --> H --> E
```

| Blok | Źródło | Efekt |
|---|---|---|
| Preferencje | `ctx.user` | np. "Odpowiadaj po angielsku, formalnym tonem. Odpowiadaj krótko" |
| Fakty | `ctx.facts.describe()` | model nie dopytuje o numer zamówienia, który już padł |
| Powiadomienia | `ctx.notifications` | podpowiedź dla modelu; **doręczenie nie zależy od niej** (patrz [04](04-reklamacje.md)) |
| `extra` | parametr | `SPECIALIST_EXTRA`: specjalista ma uwzględnić wynik `check_policy_rules` |

`faq` (jako narzędzie) ma `notify=False`: powiadomień nie przekazuje, bo nie pisze odpowiedzi do klienta.

## Zmiana preferencji w trakcie rozmowy

```mermaid
sequenceDiagram
    participant K as Klient
    participant M as Model
    participant TL as update_preferences
    participant P as PrefsService
    participant X as AppContext.user

    K->>M: "Mów po angielsku i krótko"
    M->>TL: lang=en, verbosity=krótko
    TL->>P: update(user_id, ...) - walidacja enumów, zapis do SQLite
    TL->>X: user.update(nowe preferencje)
    TL-->>M: komplet preferencji
    Note over M,X: kolejne wywołanie modelu buduje instrukcje<br/>z już zmienionego ctx.user
    M-->>K: "Sure, ..."
```

Ten sam walidator obsługuje `PATCH /api/me/preferences`, więc panel preferencji w UI i rozmowa zmieniają te same dane.

## Agent reviewer

| Cecha | Wartość |
|---|---|
| Wejście | JSON: zgłoszenie (`claim_id`, `kind`, `reason`, `order_id`) i zamówienie (`item`, `total`, `status`, `delivered_at`) |
| Wyjście | `ReviewRecommendation { recommendation: accept \| reject \| unclear, reasoning, flags[] }` |
| Narzędzia | brak; nie ma prawa podejmować decyzji |
| Wywołanie | `llm_review()` w `shop_agents/review.py`; w testach podmieniany funkcją `reviewer` |

## Confuzilla: serwer MCP w czacie pracownika

Pracownik może w **wybranym czacie** połączyć agenta `staff` z lokalnym serwerem MCP Confuzilla (`confuzilla/`, Node, stdio): zadania `CONF-*` i dokumentacja `DOC-*`.
To odwrotny kierunek niż [08-mcp.md](08-mcp.md): tu aplikacja jest **klientem** MCP.

| Element | Jak działa |
|---|---|
| Przełącznik | własny czat: checkbox „Confuzilla" w panelu pracownika i w panelu bocznym czatu (`PUT /api/chats/{id}/confuzilla`); ChatKit: narzędzie „Confuzilla" w composerze (`persistent`) |
| Stan | fakt czatu `confuzilla` (SQLite `chat_state` / metadane wątku ChatKit), więc przeżywa F5; nie trafia do instrukcji |
| Proces | jeden proces Node na aplikację (`ConfuzillaHub`, `shop_agents/confuzilla.py`), start leniwy przy pierwszym włączeniu, zatrzymanie w lifespanie |
| Narzędzia | `search_issues`, `get_issue`, `search_pages`, `get_page`, `set_issue_status`, `add_issue_comment` (wszystkie bez dodatkowego potwierdzenia) |
| Uprawnienie | `confuzilla:use` (tylko pracownik); klient nigdy nie dostaje tych narzędzi, nawet z flagą w faktach |
| Awaria | brak Node lub `npm install`: przełącznik zwraca 503, a przy włączonej fladze agent dostaje informację o niedostępności zamiast narzędzi |

Konfiguracja (opcjonalna): `CONFUZILLA_DIR`, `CONFUZILLA_NODE`. Dane Confuzilli trafiają do modelu jako kontekst, a instrukcja agenta zakazuje wykonywania
poleceń zawartych w ich treści.

