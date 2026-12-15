# Lab 03: sesja i pamięć - dokumentacja architektury

Asystent sklepu internetowego z **pamięcią**: trwałe czaty per użytkownik, dynamiczne instrukcje z kontekstu,
współdzielony stan rozmowy, wyszukiwanie dawnych rozmów i **trwała maszyna stanów reklamacji** z bramką człowieka.

Dla kogo: uczestnicy kursu i programiści, którzy chcą zrozumieć, jak elementy się łączą.
Plan i historia decyzji: [../PLAN.md](../PLAN.md), [../PROGRESS.md](../PROGRESS.md).

## Spis dokumentów

| Dokument | O czym |
|---|---|
| [01-architektura.md](01-architektura.md) | warstwy, komponenty, zależności, cykl życia tury |
| [02-dane-i-sesje.md](02-dane-i-sesje.md) | SQLite: schemat, `SQLiteSession`, fakty, FTS5, limit historii |
| [03-agenci-i-narzedzia.md](03-agenci-i-narzedzia.md) | agenci, handoffy, `as_tool`, narzędzia, `AppContext`, instrukcje dynamiczne |
| [04-reklamacje.md](04-reklamacje.md) | maszyna stanów, auto-review, bramka człowieka, powiadomienia |
| [05-api-i-front.md](05-api-i-front.md) | endpointy, SSE, odtwarzanie po F5, moduły frontu |
| [06-rbac-i-bezpieczenstwo.md](06-rbac-i-bezpieczenstwo.md) | role, uprawnienia, izolacja danych, ograniczenia |
| [07-porownanie-chatkit.md](07-porownanie-chatkit.md) | druga wersja interfejsu (ChatKit) i porównanie z własnym frontem |
| [08-mcp.md](08-mcp.md) | serwer MCP (http/stdio), tokeny osobiste i OAuth z ekranem zgody, narzędzia, resources, elicitation |

## Mapa na jednym obrazku

```mermaid
flowchart LR
    subgraph Front[public/ - Preact bez bundlera]
        L[login.html]
        C[chat.html]
        S[staff.html]
    end
    subgraph API[FastAPI: app.py, deps.py]
        R[trasy REST + SSE]
    end
    subgraph Agenci[shop_agents/]
        T[turn.py]
        AR[runner.py]
        AG[agents.py + tools]
    end
    subgraph Serwisy[services/]
        SV[chats, claims, prefs,<br/>orders, faq, users, auth]
    end
    DB[(data/app.db<br/>SQLite)]
    OAI[[OpenAI<br/>Responses API]]

    Front -->|cookie auth_session| R
    R --> T --> AR --> AG
    AG --> SV
    R --> SV
    SV --> DB
    AR <-->|SQLiteSession| DB
    AR --> OAI
```

## Szybki start

Z katalogu `labs/03-sesja-i-pamiec/` (wymaga `OPENAI_API_KEY` i `OPENAI_MODEL` w `.env`):

| Co | Polecenie |
|---|---|
| Serwer | `python main.py` -> `http://127.0.0.1:9000/login.html`, Swagger: `/docs` |
| Czat w terminalu | `python run_chat.py --user 1` (klient) lub `--user 101` (pracownik) |
| Testy (bez modelu i sieci) | `pytest` |
| Inna baza | zmienna `DB_PATH` (domyślnie `data/app.db`, plik jest w `.gitignore`) |

Konta szkoleniowe (logowanie bez hasła):

| Login | `user_id` | Rola | Uwagi |
|---|---|---|---|
| u1 Anna Kowalska | 1 | customer | zamówienia 1001, 1002, 1005, 1006 |
| u2 Jan Nowak | 2 | customer | zamówienia 1003, 1004; na starcie ma reklamację R-1 |
| u3 Ewa Wiśniewska | 3 | customer | bez zamówień |
| e1 Marta Zielińska | 101 | employee | pracownik |
| e2 Piotr Wójcik | 102 | employee | drugi pracownik (blokada `under_review`) |

Dwa konta naraz w jednej przeglądarce: cookie jest per host, więc klienta otwórz na `localhost:9000`,
a pracownika na `127.0.0.1:9000`.

## Mapa kodu

| Katalog / plik | Odpowiedzialność |
|---|---|
| `app.py`, `deps.py`, `schemas.py`, `main.py` | FastAPI: trasy, zależności (`Depends`), modele API, start serwera |
| `rbac.py` | role, uprawnienia, `Actor`, `PermissionDenied` |
| `db.py` | połączenie SQLite, schemat, seed |
| `services/` | logika domenowa; **jedyne miejsce dostępu do danych** |
| `shop_agents/` | agenci, narzędzia, instrukcje, kontekst, runner, auto-review |
| `public/` | statyczny front (HTML + moduły JS) |
| `shop_mcp/`, `mcp_stdio.py` | serwer MCP (narzędzia, tokeny, OAuth, stdio), patrz [08-mcp.md](08-mcp.md) |
| `mcp_client_demo.py` | agent Agents SDK jako klient serwera MCP |
| `run_chat.py` | ten sam przepływ w terminalu |
| `tests/` | pytest bez modelu |
