# 06. RBAC i bezpieczeństwo

Mini RBAC: dwie role, uprawnienia jako stałe w `rbac.py`, egzekwowane na dwóch poziomach.
To model szkoleniowy: **logowanie jest bez hasła**, nie używaj go jako wzorca uwierzytelniania produkcyjnego.

## Role i uprawnienia

| Uprawnienie | customer | employee |
|---|:-:|:-:|
| `orders:read_own` | tak | - |
| `orders:read_all` | - | tak |
| `claims:create_own` | tak | - |
| `claims:read_own` | tak | - |
| `claims:read_all` | - | tak |
| `claims:review` (przejęcie, accept, reject) | - | tak |
| `chats:read_own` | tak | tak |
| `chats:read_all` | - | tak |
| `prefs:write_own` | tak | tak |
| `confuzilla:use` (narzędzia serwera MCP Confuzilla w czacie) | - | tak |

`Actor(user_id, role)` jest niezmienny i budowany z sesji logowania (`ActorDep`). Ma `can()` i `require()`;
brak uprawnienia to `PermissionDenied`.

## Dwa poziomy egzekwowania

```mermaid
flowchart TB
    subgraph L0[Tożsamość]
        CK[cookie auth_session] --> AS[(auth_sessions)] --> AC[Actor]
    end
    subgraph L1[Poziom 1: widoczność narzędzi]
        IE[function_tool is_enabled = requires perm]
    end
    subgraph L2[Poziom 2: serwisy]
        SV[actor.require / can wewnątrz metod serwisów]
    end
    AC --> IE
    AC --> SV
    IE -->|model woła narzędzie| SV
    REST[trasy REST] --> SV
    SV -->|naruszenie| PD[PermissionDenied -> 403 / error w narzędziu]
```

- **Poziom 1** ukrywa narzędzia przed modelem (klient nie widzi `take_claim`). Wygoda i mniej pokus dla modelu,
  ale **nie zabezpieczenie**.
- **Poziom 2** to właściwa ochrona: te same metody serwisów obsługują narzędzia i REST, więc nie da się jej obejść
  ani promptem, ani wołaniem API bezpośrednio.

## Izolacja danych

| Zasób | Reguła |
|---|---|
| Zamówienia, przesyłki | klient widzi tylko swoje; cudze zwraca "nie znaleziono" (nie ujawniamy, że istnieją) |
| Zgłoszenia | klient widzi własne; cudze to `not_found`; pracownik widzi wszystkie |
| Czaty | `ChatService.get(chat_id, user_id)`; cudzy czat = 404 |
| Sesja SDK | klucz `u{user_id}:{chat_id}` składa serwer, nie klient |
| Wyszukiwanie rozmów | klient: zawsze własne (`user_id` z kontekstu, nie od modelu); cudzy `user_id` wymaga `chats:read_all` |
| Decyzja o zgłoszeniu | tylko pracownik, który je przejął; drugi dostaje konflikt |

Argumenty od modelu nigdy nie decydują o tożsamości: narzędzia biorą `user_id` i rolę z `AppContext`.
Model może podać tylko identyfikatory zasobów (np. `order_id`), które serwis i tak sprawdza pod kątem własności.

## Decyzje projektowe

| Temat | Decyzja | Powód |
|---|---|---|
| Zwrot pieniędzy | tylko jako efekt przejścia grafu do `accepted` | klient ani model nie mogą "wywołać" zwrotu rozmową |
| Decyzja pracownika | agent `staff` wykonuje `decide_claim` po wyraźnej decyzji w rozmowie; serwis wymaga przypisania | człowiek zostaje w pętli |
| Auto-akceptacja | wąska reguła (zwrot, okno 14 dni, <= 200 zł); reklamacje nigdy | ograniczenie ryzyka decyzji bez człowieka |
| Rekomendacja LLM | doradcza, w osobnym polu; agent `reviewer` nie ma narzędzi | model nie zmienia stanu |
| Ciasteczko | `httponly`, `samesite=lax`; sesje w SQLite | przetrwanie restartu, brak dostępu z JS |

## Znane ograniczenia

| Ograniczenie | Skutek |
|---|---|
| Brak haseł, `/api/users` publiczne | wyłącznie na potrzeby szkolenia |
| Brak `secure` na cookie, brak CSRF | działa po HTTP na localhost; w produkcji trzeba dodać |
| SQLite, jeden proces | brak wielu workerów; sesje i blokady czatów są per proces |
| Wywołania `sqlite3` są synchroniczne w trasach `async` | akceptowalne dla dema (krótkie operacje), nie dla dużego ruchu |
| Powiadomienia tylko przy następnej turze klienta | brak pushu; 🔔 nie jest zapisane w sesji |
| Przeglądarka ładuje Preact z `esm.sh` | wymaga internetu |
| Kanał powiadomień (`email`/`sms`) to deklaracja | brak realnej wysyłki |
| Model może nie wołać `remember_*` i `update_preferences` | fakty i preferencje bywają niepełne; sesja nadal trzyma historię |
| Wyszukiwanie FTS bez stemmingu | skrócone prefiksy pokrywają większość odmian, nie wszystkie |
