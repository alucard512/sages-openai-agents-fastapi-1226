# 08. Serwer MCP

Ten sam sklep (zamówienia, reklamacje, preferencje, zasady, wyszukiwanie rozmów) wystawiony jako **serwer MCP**
dla Claude Code i innych klientów MCP. Zasada jak w wersji ChatKit: **te same serwisy i reguły RBAC, inny transport**.

Plan i decyzje: [../PLAN-MCP.md](../PLAN-MCP.md), [../PROGRESS-MCP.md](../PROGRESS-MCP.md).

## 1. Architektura

```mermaid
flowchart LR
    CC["Claude Code"] -->|"http + Bearer (token osobisty)"| MCP["/shop-mcp<br/>Streamable HTTP"]
    CC -->|"OAuth: /authorize /token /register"| OA["serwer autoryzacji<br/>shop_mcp/oauth.py"]
    CC -->|"stdio + SHOP_MCP_TOKEN"| ST["python mcp_stdio.py"]
    WEB["Przeglądarka<br/>cookie auth_session"] --> CONS["/mcp-consent<br/>ekran zgody"]
    WEB --> TOK["/mcp-tokens.html<br/>tokeny osobiste"]
    OA -.przekierowanie.-> CONS
    MCP --> SH["ShopContext<br/>tożsamość + RBAC + audyt"]
    ST --> SH
    SH --> SV[services/*]
    SH --> AG["shop_agents/*<br/>ask_assistant, check_policy_rules"]
    SV --> DB[(data/app.db)]
```

| Element | Plik |
|---|---|
| Serwer, filtrowanie list wg roli, montaż w FastAPI | `shop_mcp/server.py`, `shop_mcp/router.py` (`setup_mcp`) |
| Tożsamość, sprawdzenie uprawnień, audyt, błędy | `shop_mcp/identity.py`, `shop_mcp/rules.py`, `shop_mcp/audit.py` |
| Narzędzia, resources, prompts | `shop_mcp/tools.py`, `agent_tool.py`, `resources.py`, `prompts.py` |
| Tokeny (PAT, OAuth) i weryfikacja | `shop_mcp/tokens.py`, `auth.py`, `oauth.py` |
| stdio | `shop_mcp/__main__.py`, `mcp_stdio.py` |

## 2. Logowanie: dwa warianty

| | Token osobisty (PAT) | OAuth z ekranem zgody |
|---|---|---|
| Dla kogo | najprostsza ścieżka, skrypty, stdio | „prawdziwe" logowanie z Claude Code |
| Jak | `/mcp-tokens.html` -> „Utwórz token" (ważny 24 h) | `claude mcp add --transport http shop http://localhost:9000/shop-mcp`, potem `/mcp` w Claude Code |
| Tożsamość | użytkownik zalogowany w przeglądarce w chwili tworzenia | użytkownik, który kliknął „Zezwól" na ekranie zgody |
| Ważność | 24 h, można unieważnić | access 1 h, refresh 30 dni (rotacja), można unieważnić |

Przepływ OAuth (rejestracja klienta DCR tylko dla adresów zwrotnych na `localhost`, PKCE obsługuje SDK):

```mermaid
sequenceDiagram
    participant C as Claude Code
    participant S as Serwer (9000)
    participant B as Przeglądarka
    C->>S: POST /shop-mcp (bez tokenu)
    S-->>C: 401 + WWW-Authenticate (metadane)
    C->>S: GET /.well-known/..., POST /register
    C->>B: otwiera /authorize?...&code_challenge
    B->>S: GET /authorize
    S-->>B: 302 /mcp-consent?req=ID
    B->>S: GET /mcp-consent (cookie auth_session)
    Note over S,B: brak sesji -> /login.html?next=/mcp-consent...
    S-->>B: ekran zgody (kto, jakie uprawnienia, CSRF)
    B->>S: POST /mcp-consent (Zezwól)
    S-->>B: 303 localhost:PORT/callback?code&state
    B->>C: callback
    C->>S: POST /token (code + code_verifier)
    S-->>C: access + refresh
    C->>S: POST /shop-mcp (Bearer)
```

Ekran zgody jest renderowany po stronie serwera i związany z cookie sesji. Token CSRF to `sha256(token sesji + id żądania)`.
Żądanie i kod autoryzacyjny są jednorazowe. Rola nie jest zapisana w tokenie: czytamy ją z bazy przy każdym wywołaniu.

## 3. Uruchamianie i podłączanie

Z katalogu `labs/03-sesja-i-pamiec/`:

| Wariant | Polecenie |
|---|---|
| Serwer (REST + ChatKit + MCP w jednym procesie) | `python main.py` |
| http + token | `claude mcp add --transport http shop http://localhost:9000/shop-mcp --header "Authorization: Bearer shp_..."` |
| http + OAuth | `claude mcp add --transport http shop http://localhost:9000/shop-mcp` |
| stdio | `claude mcp add --transport stdio --env SHOP_MCP_TOKEN=shp_... shop -- python /pełna/ścieżka/mcp_stdio.py` |
| Klient Agents SDK | `SHOP_MCP_TOKEN=shp_... python mcp_client_demo.py` |

Gotowe polecenia (ze ścieżką interpretera) pokazuje strona `/mcp-tokens.html`. Zmienna `MCP_PUBLIC_URL` zmienia publiczny adres
serwera (domyślnie `http://localhost:9000`).

**stdio vs http:** stdio uruchamia osobny proces potomny na komputerze klienta (token w zmiennej środowiskowej, sprawdzany
przy każdym wywołaniu). http działa w procesie aplikacji i obsługuje OAuth; oba warianty mają ten sam kod narzędzi.

**Dlaczego `/shop-mcp`, a nie `/mcp`:** na maszynie deweloperskiej coś na drodze loopback przepisywało odpowiedzi na żądania
ze ścieżką kończącą się segmentem `/mcp` (nagłówek `transfer-encoding: chunked` bez ramek, klient kończył błędem
`InvalidHTTPResponse`). Serwer wysyłał poprawne bajty. Ścieżka jest stałą `MCP_PATH` w `shop_mcp/identity.py`.

## 4. Narzędzia, resources, prompts

Widoczność zależy od roli (poziom 1 RBAC, `rules.py`); serwisy i tak odrzucą wywołanie bez uprawnień (poziom 2).

| Narzędzie | Rola | Uwagi |
|---|---|---|
| `get_user_orders`, `get_order`, `get_tracking` | klient | tylko własne zamówienia |
| `get_user_claims`, `get_claim_status`, `create_claim` | klient | `create_claim` planuje auto-review; elicitation uzupełnia formularz |
| `update_preferences`, `search_rules` | wszyscy | |
| `search_my_chats` / `search_chats` | klient / pracownik | wyszukiwanie w historii czatów |
| `list_claims_queue`, `get_claim`, `take_claim`, `decide_claim` | pracownik | `decide_claim` pyta o potwierdzenie i powód odrzucenia |
| `get_customer_orders` | pracownik | |
| `ask_assistant` | wszyscy | pełny agent sklepu jako narzędzie (wymaga modelu, limit 60 s, raportuje postęp) |
| `check_policy_rules` | wszyscy | agent-ekspert od regulaminu jako narzędzie |

| Resource | Zawartość |
|---|---|
| `shop://rules`, `shop://me` | regulamin, profil zalogowanego |
| `shop://me/orders`, `shop://claims/{claim_id}` | zamówienia klienta, zgłoszenie |
| `shop://staff/queue` | kolejka (pracownik) |

Prompts (w Claude Code jako `/mcp__shop__<nazwa>`): `zglos_zwrot`, `status_zgloszen`, `przeglad_kolejki`.

**Narzędzia ręczne a agenci.** Narzędzia MCP są napisane ręcznie, a test `tests/test_mcp_parity.py` pilnuje, żeby miały te same
nazwy, parametry i widoczność co narzędzia agentów (z jawnie opisanymi wyjątkami).

## 5. Elicitation

Formularz zgłoszenia i potwierdzenie decyzji realizują resolvery `Elicit`/`Resolve` z SDK, które działają w starej
i nowej (2026-07-28) rewizji protokołu. Gdy klient nie deklaruje elicitation, narzędzie działa bez pytania (odrzucenie
bez powodu zwraca błąd z prośbą o `reason`).

## 6. Bezpieczeństwo

- Tożsamość wyłącznie z tokenu; argumenty narzędzi nigdy nie niosą `user_id`.
- Tokeny w bazie tylko jako SHA-256 (jawna wartość widoczna raz); unieważnianie od razu działa.
- Audyt wywołań (`mcp_audit`: narzędzie, wynik, czas - bez argumentów), podgląd `GET /api/mcp/audit`.
- DCR akceptuje tylko adresy zwrotne `http://localhost|127.0.0.1|[::1]`.
- Tylko jeden scope `shop`; uprawnienia wynikają z roli konta.

## 7. Testy

`pytest` (bez modelu i prawdziwej sieci): `test_mcp_tokens`, `test_mcp_tools`, `test_mcp_parity`, `test_mcp_http`,
`test_mcp_oauth`, `test_mcp_stdio` (w tym prawdziwy proces potomny).
`ask_assistant`, `check_policy_rules` i `mcp_client_demo.py` wymagają modelu i nie są objęte testami automatycznymi.
