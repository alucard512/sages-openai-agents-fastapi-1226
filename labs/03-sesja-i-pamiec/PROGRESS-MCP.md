# Postęp: serwer MCP (Lab 03)

Plan: [PLAN-MCP.md](PLAN-MCP.md). Legenda: ⬜ do zrobienia · 🔄 w toku · ✅ zrobione · ⚠️ zrobione z uwagami · ❌ zablokowane (szczegóły niżej)

## Etapy

| # | Etap | Status | Uwagi |
|---|---|---|---|
| 0 | Spike: MCPServer w FastAPI, lifespan, `.well-known`, elicitation, lista per rola | ✅ | wnioski w D1-D5 |
| 1 | Tokeny (PAT 24 h) + `ShopTokenVerifier` + `/mcp-tokens.html` | ✅ | backend, strona (`mcp-app.js`), testy |
| 2 | Narzędzia klienta i pracownika + audyt + auto-review | ✅ | `shop_mcp/tools.py`, test spójności z agentami |
| 3 | stdio (`python -m shop_mcp`, `mcp_stdio.py`) | ✅ | test w procesie i z prawdziwym procesem potomnym |
| 4 | `ask_assistant` + `check_policy_rules` | ✅ | testowane z fałszywym agentem (bez modelu) |
| 5 | Elicitation (form) | ✅ | resolvery `Elicit`/`Resolve`, testy w obu rewizjach protokołu |
| 6 | Resources + prompts | ✅ | widoczność per rola |
| 7 | OAuth + ekran zgody (cookie) | ✅ | `oauth.py`, `/mcp-consent`, `test_mcp_oauth.py` (pełny przepływ DCR -> zgoda -> token -> refresh) |
| 8 | Demo klienta Agents SDK | ⚠️ | `mcp_client_demo.py` napisany, tylko sprawdzona składnia (wymaga modelu i działającego serwera) |
| 9 | Dokumentacja `docs/08-mcp.md` | ✅ | + wpisy w `docs/README.md`, `.env.example`, pin `mcp` w `requirements.txt` |
| T | Testy (`pytest`, bez modelu) | ✅ | cały zestaw: 84 przechodzi (w tym `test_mcp_*`) |

## Decyzje i problemy w trakcie

| # | Sytuacja | Decyzja / rozwiązanie |
|---|---|---|
| D1 | Spike: trasy SDK wpięte do FastAPI w korzeniu | `MCPServer.streamable_http_app()` zwraca osobną aplikację Starlette z middleware (`AuthenticationMiddleware`, `AuthContextMiddleware`). Wpinamy same trasy (`app.router.routes.extend`) **przed** `StaticFiles` i nakładamy middleware ręcznie na trasę `/mcp` (`shop_mcp/server.py: http_routes`). Lifespan: `session_manager.run()` w lifespanie `create_app()`. Działa (test `test_mcp_http.py`) |
| D2 | Spike: filtr listy narzędzi per rola | `MCPServer.list_tools/list_resources/list_resource_templates/list_prompts` są nadpisywane w podklasie `ShopMCPServer` i filtrują wg `rules.py` (tożsamość z `get_access_token()`). Nie trzeba osobnych serwerów per rola |
| D3 | Spike: elicitation w SDK 2.x | `ctx.elicit()` działa tylko w starszych rewizjach protokołu (klient w trybie nowym dostaje `NoBackChannelError`). **Decyzja:** elicitation przez resolvery `Elicit` + `Resolve` (SDK sam wybiera zapytanie w trakcie wywołania albo `InputRequiredResult`). Resolver zwraca `None`, gdy klient nie zadeklarował elicitation lub brak uprawnień - bezpieczna degradacja (brak pytania, narzędzie działa/zwraca zrozumiały błąd) |
| D4 | Spike: lokalne testy sieciowe (curl/httpx do uvicorn na ścieżce kończącej się na `/mcp`) | Odpowiedzi nieautoryzowane (JSON) były obcinane (`chunked` bez zakończenia, brak `content-length`) wyłącznie dla ścieżek `*/mcp`, także w trywialnej aplikacji Starlette bez kodu SDK - artefakt środowiska (prawdopodobnie piaskownicy/proxy w tym środowisku), nie kodu. **Decyzja:** testy bez prawdziwej sieci (in-memory `Client`, `TestClient`); ścieżka `/mcp` zostaje (konwencja Claude Code). Do sprawdzenia przez użytkownika na własnej maszynie |
| D5 | Spike: tożsamość w testach in-memory | `auth_context_var` (contextvar SDK) ustawiany w teście zastępuje nagłówek Authorization; `ShopContext.user()` czyta `get_access_token()` |
| D6 | Q4 (ręczne narzędzia) a ryzyko rozjazdu | `tests/test_mcp_parity.py`: te same nazwy, parametry i widoczność co narzędzia agentów; wyjątki: `remember_*` (tylko agenci), `ask_assistant`/`check_policy_rules` (tylko MCP), `search_rules` także dla pracownika |
| D7 | Brak elicitation u klienta przy `decide_claim(accept)` | Narzędzie działa bez pytania (zgodę daje własne potwierdzanie narzędzi klienta przy `destructiveHint`); odrzucenie bez powodu -> błąd z prośbą o `reason` |
| D8 | Stdio: wygaśnięcie tokenu w trakcie życia procesu | `SHOP_MCP_TOKEN` jest weryfikowany przy **każdym** wywołaniu (nie tylko na starcie) |
| D9 | `mcp_stdio.py` w katalogu laba | `claude mcp add --transport stdio` nie zna katalogu roboczego; skrypt działa z dowolnego `cwd`. Polecenie na stronie tokenów używa `sys.executable` serwera |
| D10 | `create_claim` przez MCP bez czatu | `chat_id=None` (serwis na to pozwala); auto-review planowane w `ShopContext.schedule_review` |
| D11 | Ekran zgody OAuth | Renderowany po stronie serwera (HTML, bez bundlera), związany z cookie sesji; CSRF = sha256(token sesji + id żądania); brak sesji -> `/login.html?next=/mcp-consent?req=...` (`login-app.js` przyjmuje tylko lokalne ścieżki w `next`) |
| D12 | Token OAuth a rola | Rola nie jest w tokenie; uprawnienia pokazane na ekranie zgody wynikają z roli zalogowanego konta |
| D13 | `mcp` w `requirements.txt` | Przypięte `mcp>=2.3,<3` (wcześniej tylko tranzytywnie przez `openai-agents`) |
| D14 | Nowe zmienne środowiskowe | `MCP_PUBLIC_URL`, `SHOP_MCP_TOKEN`, `MCP_URL` w `.env.example` (zakomentowane) |
| D15 (zastąpione przez D17) | Klient (Claude Code) kończył `InvalidHTTPResponse` przy pobieraniu `/.well-known/oauth-protected-resource/mcp` - **to nie był artefakt piaskownicy (koryguje D4)** | Zbadane: aplikacja i uvicorn/h11 wysyłają poprawny `content-length`, ale klient dostaje `transfer-encoding: chunked` bez ramek. Dotyczy wyłącznie żądań, których ścieżka kończy się segmentem `mcp` (`/mcp`, `/mcp/`, `/x/mcp`; nie `/shop-mcp`, `/mcp/v1`, `/api/mcp/info`), także w trywialnej aplikacji i dla `127.0.0.1` - czyli coś na tej maszynie (poza kodem) przepisuje ruch loopback. **Decyzja:** endpoint pod `/shop-mcp` (`MCP_PATH` w `identity.py`), metadane pod `/.well-known/oauth-protected-resource/shop-mcp`. Przyczyny systemowej nie ustalono |

## Do weryfikacji przez użytkownika na końcu

- `claude mcp add` (http z nagłówkiem, http z OAuth, stdio) i działanie z prawdziwym Claude Code (w tym D15: odpowiedź 401 na `/shop-mcp`).
- `ask_assistant`, `check_policy_rules` i demo Agents SDK wymagają modelu - nie były uruchamiane.
- `python mcp_client_demo.py` (token z `/mcp-tokens.html` w `SHOP_MCP_TOKEN`).
- Elicitation w prawdziwym Claude Code (formularz zgłoszenia, potwierdzenie decyzji).
- D16 (uzupełnienie D15, po teście użytkownika): zmiana ścieżki na `/shop-mcp` **nie wystarczyła** - `claude mcp login` dalej kończył `InvalidHTTPResponse` przy pobieraniu metadanych. Prawdziwy wyzwalacz to nagłówek żądania `MCP-Protocol-Version` (klient MCP wysyła go także przy pobieraniu `.well-known`): dla takich żądań pośrednik na loopbacku zamienia odpowiedź z `Content-Length` na `Transfer-Encoding: chunked` bez ramek. Odpowiedź, którą serwer sam wysyła jako chunked (bez `Content-Length`), przechodzi nietknięta. **Decyzja:** middleware `ChunkedForMcpClients` (`shop_mcp/server.py`) usuwa `Content-Length` z odpowiedzi na żądania z `MCP-Protocol-Version`; test `test_klient_mcp_dostaje_odpowiedz_bez_content_length`. Ścieżka `/shop-mcp` zostaje (wcześniej wywołanie samej ścieżki `/mcp` też było psute). Pośrednika nie identyfikowano.
- D17 (decyzja użytkownika): **przywrócono ścieżkę `/mcp`** (konwencja Claude Code, metadane pod `/.well-known/oauth-protected-resource/mcp`). Problem z D15/D16 rozwiązuje wyłącznie middleware `ChunkedForMcpClients`, który usuwa `Content-Length` z odpowiedzi dla ścieżek kończących się `/mcp` oraz dla żądań z `MCP-Protocol-Version`. Metadane serwera autoryzacji ogłaszają też metodę `none` (klient publiczny + PKCE).
