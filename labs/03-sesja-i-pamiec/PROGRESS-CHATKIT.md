# Postęp: wersja ChatKit (Lab 03)

Plan: [PLAN-CHATKIT.md](PLAN-CHATKIT.md). Porównanie: [docs/07-porownanie-chatkit.md](docs/07-porownanie-chatkit.md).
Legenda: ⬜ do zrobienia · 🔄 w trakcie · ✅ gotowe · ⚠️ gotowe z zastrzeżeniem · ❌ problem nierozwiązany.

## Etapy

| # | Etap | Status | Uwagi |
|---|---|---|---|
| 0 | Zależność `openai-chatkit==1.6.6`, szkielet `chatkit_app/`, router `/ck/chatkit`, ekrany `ck-chat.html` / `ck-staff.html` | ⚠️ | backend zweryfikowany; ekrany nie obejrzane w przeglądarce (P1) |
| 1 | `SqliteStore` + tabele `ck_*` + testy | ✅ | `tests/test_ck_store.py` (5) |
| 2 | `ShopChatKitServer.respond()`: agenci, instrukcje, fakty w metadanych, handoffy jako workflow | ✅ | żywy model: handoff → workflow, widget, komentarz |
| 3 | Widgety klienta + akcje (zamówienia, formularz reklamacji, preferencje) | ⚠️ | akcje i widgety sprawdzone testami i curl; render i kształt payloadu formularza w UI - do weryfikacji (P2) |
| 4 | Ekran pracownika: kolejka, przejęcie, decyzja z powodem | ⚠️ | żywy model + akcje przez curl OK; UI do weryfikacji |
| 5 | Powiadomienia: dopisanie widgetu przy `threads.get_by_id` + `fetchUpdates()` co 5 s | ⚠️ | serwer OK (test + curl); czy `fetchUpdates()` woła `threads.get_by_id` - do weryfikacji (P3) |
| 6 | Wyszukiwanie rozmów (`ck_items_fts`, adapter `CkChats`) + start screen | ✅ | start screen i podpowiedzi w `ck-*.html` |
| 7 | `docs/07-porownanie-chatkit.md` (4 diagramy zwalidowane) | ✅ | |

Testy: `53 passed` (42 dotychczasowe + 5 store + 6 serwer/akcje). Evali nie uruchamiano.

## Decyzje podjęte w trakcie

| # | Decyzja | Powód |
|---|---|---|
| Y1 | Widgety budowane klasami Pythona (`Card`, `ListView`, ...), mimo ostrzeżenia paczki o preferowanych szablonach `.widget`; ostrzeżenie wyciszone w `widgets.py` | czytelniejsze w labie, brak edytora Widget Builder |
| Y2 | Ekrany jako statyczne pliki `/ck-chat.html`, `/ck-staff.html` (nie trasy `/ck/chat`) | spójne z istniejącym montowaniem `public/`; `/ck/*` zostaje dla protokołu |
| Y3 | Wybór interfejsu na ekranie logowania (checkbox lub `?ui=chatkit`) | jedno logowanie, dwa fronty |
| Y4 | `AppContext` dostał pole `ck`; `make_triage/make_staff` przyjmują `extras` (narzędzia + wskazówka) | istniejące narzędzia i instrukcje działają bez zmian; widgety dokładane jako dodatkowe narzędzia |
| Y5 | Wyszukiwanie rozmów przez adapter `CkChats` podstawiany w `Services` | narzędzia `search_my_chats` / `search_chats` bez zmian |
| Y6 | Powiadomienia: dopisywane do wątku w `process()` dla `threads.get_by_id` oraz na początku `respond()`; tabela `notifications` wspólna z wersją A | działa dla każdej ścieżki zmiany stanu, bez haków w serwisie |
| Y7 | Wejście modelu = ostatnie 20 elementów wątku (`ThreadItemConverter`), widgety jako krótki opis (`copy_text`), workflow pomijane | odpowiednik `SessionSettings(limit=20)`; mały kontekst |
| Y8 | Akcja dodaje ukrytą notatkę (`HiddenContextItem`) i aktualizuje `thread.metadata["facts"]` | model zna zdarzenia z formularzy |
| Y9 | Przy akcji z `item_id` widget-nadawca jest zastępowany (`ThreadItemReplacedEvent`), bez `item_id` - dodawany nowy | karta zgłoszenia zmienia stan w miejscu |

## Problemy

| # | Problem | Status / obejście |
|---|---|---|
| P1 | ❌ Przeglądarka Playwright MCP niedostępna: „Browser is already in use for ...ms-playwright-mcp..." (stary proces z wcześniejszego dema trzyma profil); sprawdzenie procesów zostało zablokowane przez uprawnienia, więc nie próbowałem go zwalniać | Front ChatKit **nie obejrzany w przeglądarce**. Backend sprawdzony testami (TestClient) i na żywym serwerze przez curl (żywy model). Do ręcznej weryfikacji poniżej |
| P2 | ⚠️ Nieznany dokładnie kształt payloadu akcji z `Form` (czy pola są na wierzchu, czy zagnieżdżone) | `value()` w `actions.py` obsługuje oba warianty (`payload[key]` i `payload["form"][key]`) |
| P3 | ⚠️ Nie wiadomo, czy `fetchUpdates()` wysyła `threads.get_by_id` | jeśli nie: zmienić polling w `ck-common.js` na `chat.setThreadId(<bieżący>)` albo zostawić powiadomienia tylko przy kolejnej wiadomości |
| P4 | Nieprawidłowy JSON w `/ck/chatkit` kończy się 500 (nie 422) | zostawione - klient ChatKit zawsze wysyła poprawny JSON |
| P5 | Polskie znaki w `curl -d` pod Git Bash psują UTF-8 (test ręczny) | w smoke testach używano `\uXXXX` |

## Do weryfikacji w przeglądarce (po stronie użytkownika)

Serwer demo (moje uruchomienie): `http://localhost:9001` z bazą `data/ck-demo.db` (gitignore). Albo własny: `python main.py` i `/login.html?ui=chatkit`.

1. Klient (u1): „Pokaż moje zamówienia" → widget listy; klik w wiersz → karta zamówienia → „Zgłoś zwrot lub reklamację" → formularz → wysłanie → karta zgłoszenia R-n.
2. Zmiana preferencji formularzem (`prefs.save`) i rozmową.
3. Pracownik (e1) w drugim kontekście: „Pokaż kolejkę" → klik zgłoszenia → „Przejmij" → formularz decyzji (odrzuć z powodem).
4. U klienta w ciągu ok. 5 s pojawia się widget 🔔 bez wysyłania wiadomości (P3) i zostaje po F5.
5. Historia wątków w panelu ChatKit, F5 w środku rozmowy, wyszukiwanie („przeszukaj moje wcześniejsze rozmowy o paczce").
6. Konsola przeglądarki: brak błędów `chatkit.error`; ocena, czy `domainKey: "local-dev"` jest akceptowany.
