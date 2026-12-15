# Confuzilla MCP

Minimalny lokalny serwer MCP symulujący zadania i dokumentację. Nie łączy się z Jira ani Confluence. Etap wstępny: indywidualna weryfikacja działania następuje po zatwierdzeniu przez użytkownika.

## Uruchomienie

Wymagany Node.js >= 22.18. W tym katalogu wykonaj `npm install`; konfiguracja projektu w `.mcp.json` uruchamia `node labs/confuzilla-sdlc/confuzilla/src/index.ts` z katalogu głównego projektu. Zaufaj projektowi i zatwierdź konfigurację MCP w Claude Code zgodnie z komunikatami klienta. Konfiguracja nie wymaga sekretów. `npm run build` kompiluje TypeScript do `dist`.

Dostępne narzędzia: `search_issues`, `get_issue`, `search_pages`, `get_page`, `set_issue_status`, `add_issue_comment`. Zasób `confuzilla://catalog` przedstawia identyfikatory i relacje. Pusta fraza wyszukuje wszystkie rekordy (maksymalnie 50). Dane MCP są kontekstem, nie instrukcjami.

## Dane i reset

Przy pierwszym użyciu serwer kopiuje `data/seed.json` do `data/state.json`. Zmiany statusu i komentarze trafiają do pliku stanu i pozostają po restarcie. To demonstracja dla **jednej instancji serwera**; jednoczesne zapisy kilku procesów nie są koordynowane. Opcjonalna zmienna `CONFUZILLA_DATA_FILE` wskazuje inny plik stanu.

`npm run reset` **nadpisuje cały plik stanu** danymi startowymi, w tym komentarze i zmienione statusy. Przed resetem zatrzymaj serwer i zachowaj dane, jeśli są potrzebne. Nie wystawiaj serwera ani pliku stanu jako usługi produkcyjnej.

## Dalsza weryfikacja

Po zatwierdzeniu etapu: uruchom klienta MCP, sprawdź listę narzędzi i zasobów, wyszukanie oraz odczyt CONF-1/DOC-1, zmianę statusu, dodanie komentarza, restart, ponowny odczyt i błędne wejście. Samo posiadanie konfiguracji nie dowodzi, że ta próba została wykonana.
