# Postęp realizacji: lab 03 (sesja i pamięć)

Plan: [PLAN.md](PLAN.md). Dokumentacja architektury: [docs/README.md](docs/README.md). Zasady pracy: decyzje i problemy zapisuję tutaj wraz z najlepszą decyzją i realizuję zgodnie z nią;
problem nierozwiązany po kilku próbach zapisuję i idę dalej; testy minimalne (pytest bez modelu i sieci), **bez evali i bez uruchamiania modelu**;
weryfikację z modelem robi użytkownik na końcu.

Legenda: ⬜ do zrobienia, 🔄 w toku, ✅ gotowe, ⚠️ gotowe z uwagami, ❌ nierozwiązane (patrz problemy)

## Etapy

| Etap | Zakres | Status | Uwagi |
|---|---|---|---|
| 0 | PROGRESS.md, .gitignore, konfiguracja | ✅ | `.gitignore` z bazą już dodany |
| 1 | `db.py`, fixtures, serwisy (users, prefs, orders, faq), `rbac.py`, testy | ✅ | 8 testów |
| 2 | Graf reklamacji (`claims`, zdarzenia, `transition`, reguły), testy | ✅ | 6 testów; `auto_review` jako osobny stan (X2) |
| 3 | `AppContext`, instrukcje dynamiczne, tools, agenci customer, `run_chat.py` | ✅ | agenci, narzędzia, instrukcje dynamiczne, `run_chat.py`; testy narzędzi i RBAC |
| 4 | `staff`, `reviewer`, auto-review w tle, powiadomienia, auto-refund | ✅ | `reviewer` + `run_auto_review` z wstrzykiwanym reviewerem (test bez LLM) |
| 5 | FastAPI: logowanie, czaty, F5, SSE, REST reklamacji, wyszukiwanie | ✅ | 9 testów API z fałszywym runnerem |
| 6 | Front Preact (login, chat, staff) | ✅ | sprawdzone w przeglądarce bez modelu (login, kolejka, take/accept, nowy czat, F5) |
| 7 | Porządki, README/uwagi, końcowy przegląd | ⚠️ | PLAN zaktualizowany; **nie uruchamiano modelu** - patrz lista do weryfikacji |

## Decyzje podjęte w trakcie

| ID | Sytuacja | Decyzja |
|---|---|---|
| X1 | Otwarte P2, P3, P6-P9 z PLAN.md - użytkownik napisał "Plan OK" | Przyjmuję propozycje z planu: N=20, kod bezpośrednio w katalogu labu, pola faktów jak w sekcji 7, R-1 w `awaiting_human_review`, CDN esm.sh, id czatu w URL (`chat.html#<id>`) |
| X2 | Plan (diagram) pomija stan `auto_review`, a wybrana opcja nazw (D18) go wymieniała | Dodaję `auto_review` jako **prawdziwy stan**: `received -> auto_review -> accepted/awaiting_human_review`. Błąd LLM zostawia zgłoszenie w `auto_review` (+ zdarzenie), a start serwera ponawia review |
| X3 | Błędy domenowe: słowniki `{error}` (lab 02) vs wyjątki | Serwisy rzucają `ClaimError(code)` / `PermissionDenied`; tools zamieniają je na `{"error": ...}`, REST na 404/409/422/403 |
| X5 | Wiele równoległych tur w jednym czacie psułoby sesję | `asyncio.Lock` per czat w `app.py` |
| X6 | Brak favicony (404 w konsoli) | Ignoruję - kosmetyka |
| X4 | Brak `pytest-asyncio` w venv | Testy async przez `asyncio.run`, bez nowych zależności |
| X7 | Test na żywym modelu (gpt-4.1-mini): powiadomienie o odrzuceniu R-2 trafiało do instrukcji, ale triage ignorował je przy niezwiązanym pytaniu (3 próby, także po wzmocnieniu promptu) | Doręczenie **deterministyczne**: serwer wysyła zdarzenie SSE `notification` (i pole `notifications` w odpowiedzi JSON) przed odpowiedzią modelu, front pokazuje 🔔 w czacie. Instrukcja dla modelu zostaje jako dodatek, a `faq` jako narzędzie jej nie dostaje (`notify=False`). Ograniczenie: 🔔 nie jest zapisane w sesji, więc po F5 znika |
| X8 | `uvicorn --reload` zawiesił przeładowanie przy otwartych połączeniach (odpytywanie claims, SSE) - stary kod dalej obsługiwał żądania | `timeout_graceful_shutdown=2` w `main.py` (nieprzetestowane, w próbie serwer startowano `uvicorn app:app` bez reload) |

## Problemy

| ID | Opis | Próby | Status |
|---|---|---|---|
| - | brak nierozwiązanych | - | - |

## Do weryfikacji z modelem (po stronie użytkownika)

Uruchomienie: `python labs/03-sesja-i-pamiec/main.py` (port 9000, `/docs`, `/login.html`) albo `python labs/03-sesja-i-pamiec/run_chat.py --user 1`.
Baza: `labs/03-sesja-i-pamiec/data/app.db` (`DB_PATH` w `.env` zmienia ścieżkę). Testy: `pytest` w katalogu labu (41, bez sieci).

| # | Co sprawdzić | Dlaczego nie sprawdzone |
|---|---|---|
| 1 | Scenariusze 1-10 z PLAN.md sekcja 15 na prawdziwym modelu | częściowo wykonane na życzenie użytkownika: zamówienia, reklamacja R-2 z faktami, pytania pracownika (kolejka, zamówienia klienta, wyszukiwanie rozmów), odrzucenie R-2 przez agenta i R-1 przez panel, powiadomienie 🔔 u klienta. Nie sprawdzone: preferencje językowe, auto-accept 1006 zwrotem, blokada e2, restart serwera |
| 2 | Zmiana preferencji w trakcie tury działa od następnego wywołania modelu (instrukcje jako funkcja) | SDK woła `get_system_prompt` per wywołanie modelu (źródło `run_loop.py`), ale bez uruchomienia |
| 3 | `faq` jako `as_tool` widzi ten sam `AppContext` (fakty, `calls`) | w źródle SDK `as_tool` przekazuje `context.context`, bez uruchomienia |
| 4 | Czy modele regularnie wołają `remember_*` i `update_preferences` | zależy od promptów; ewentualnie doprecyzować `TRIAGE`/`CLAIMS` |
| 5 | Po handoffie specjalista (`orders`/`claims`) widzi poprawne fakty i preferencje po zapisie sesji | tylko test na żywym modelu |
| 6 | Streaming SSE: delty od specjalisty po handoffie, brak delt z agenta `faq` (jest narzędziem) | tylko test na żywym modelu |
| 7 | Front ładuje Preact z `esm.sh` (sprawdzone: działa w Chromium z internetem) | wymaga internetu na szkoleniu |
