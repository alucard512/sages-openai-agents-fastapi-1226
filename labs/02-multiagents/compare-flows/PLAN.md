# Plan: porównanie przepływów multi-agentowych (`compare-flows`)

> Status: **ZAIMPLEMENTOWANE I PRZETESTOWANE** - postęp, decyzje podjęte w trakcie i wyniki w [PROGRESS.md](PROGRESS.md); podsumowanie wyników w sekcji 11.

## 1. Cel

Jeden scenariusz biznesowy (sklep: zamówienia, zasady, reklamacje) zaimplementowany
**kilkoma sposobami orkiestracji agentów**, a potem zmierzony tym samym zestawem evali.
Wynik: tabela porównawcza - poprawność, kolejność przekazań, czas, tokeny.

| Warstwa | Co powstaje |
|---|---|
| Services | 4 serwisy + dane przykładowe (users, orders, faq, claims) |
| Agents | orders, faq, claims (wspólni) + triage/router (per workflow) |
| Workflows | 4 bazowe pliki, warianty jako **zwykłe argumenty** (bez fabryk i configów) |
| Evals | wspólny runner, przypadki, asercje, metryki, tabela + JSON |

**Zasada projektowa:** agenci i narzędzia są wspólne, różni się tylko *sposób ich połączenia*.
Kod ma być przejrzysty i łatwy do ręcznych eksperymentów: warianty to argumenty funkcji
z wartościami domyślnymi (`run(query, ctx, parallel=False)`), a nie rozbudowana konfiguracja.

## 2. Architektura

```mermaid
flowchart LR
    U[Użytkownik] --> F{Workflow}
    F --> T[Triage / Router]
    T --> O[Orders]
    T --> Q[FAQ]
    T --> C[Claims]
    O --> SO[OrderService]
    Q --> SF[FaqService]
    C --> SC[ClaimService]
    SO --> D[(fixtures)]
    SF --> D
    SC --> D
```

## 3. Services + fixtures

Dane w pamięci, wstrzykiwane przez konstruktor (jak w `01-fastapi/fastapi_order_tracking/services.py`),
ale **własne** fixtures w tym labie (Q1). Cudze zasoby = "nie znaleziono" (nie ujawniamy istnienia).

| Serwis | Metody | Reguły |
|---|---|---|
| `UserService` | `get_user(user_id)` | profil lub `None` |
| `OrderService` | `get_user_orders(user_id)`, `get_order(order_id, user_id)`, `get_tracking(tracking_id, user_id)` | własność zamówienia i przesyłki |
| `FaqService` | `search(query)` | **dopasowanie słów kluczowych** (Q2), deterministyczne |
| `ClaimService` | `get_user_claims(user_id)`, `create_claim(user_id, order_id, kind, reason)`, `refund(user_id, claim_id)` | własność, okno zwrotu (np. 14 dni od dostawy), brak duplikatów, stan mutowalny |

### Fixtures

| Obiekt | Pokrycie |
|---|---|
| 3 użytkowników (jeden bez zamówień) | brak danych, izolacja użytkowników |
| ~5 zamówień: w realizacji, wysłane, dostarczone w oknie zwrotu, dostarczone poza oknem, anulowane | statusy; zwrot dozwolony / niedozwolony |
| 2 przesyłki (InPost, DPD) | tracking |
| ~8-10 reguł FAQ: zwroty, reklamacje/rękojmia, dostawa, płatności, anulowanie, koszty zwrotu, czas zwrotu środków | pytania o zasady |
| 1-2 istniejące reklamacje | lista reklamacji, duplikat |
| stała "dzisiejsza data" w fixtures | deterministyczne okno zwrotu w evalach |

Evale tworzą **świeże serwisy na każdy przebieg** (refund mutuje stan).

## 4. Agenci

| Agent | Rola | Narzędzia | `handoff_description` |
|---|---|---|---|
| `orders` | statusy zamówień i dostaw | `get_user_orders`, `get_order`, `get_tracking` | "Status zamówień i dostaw" |
| `faq` | odpowiada na pytania o zasady | `search_rules` | "Zasady zamówień i zwrotów" |
| `claims` | przyjmuje reklamacje, wykonuje zwroty | `get_user_claims`, `create_claim`, `refund` | "Reklamacje i zwroty pieniędzy" |
| `triage` | decyduje komu przekazać lub dopytuje | zależnie od workflow (handoffy / as_tool) | - |
| `router` (tylko W4) | zwraca `RoutingDecision` (bez narzędzi) | - | - |

- `orders`, `faq`, `claims` budowane funkcjami `make_orders()`, `make_faq()`, `make_claims()` -
  **każde wywołanie zwraca nowego agenta** (workflow mutują `handoffs`, więc nie dzielimy instancji).
- `triage` jest definiowany **wewnątrz każdego workflow** (prompty różnią się: handoffy vs narzędzia) - czytelniej niż parametryzowany builder.
- Refund: agent `claims` **pyta użytkownika o zgodę przed `refund`** (Q3); serwis dodatkowo waliduje własność i okno zwrotu.
- Kontekst: `UserContext(user_id, email, users, orders, faq, claims)` - tożsamość z kontekstu, model jej nie widzi.
- Jeden `OPENAI_MODEL` dla wszystkich agentów (Q8). Prompty i komentarze po polsku.

## 5. Workflows

4 pliki bazowe, warianty = argumenty z domyślnymi wartościami (Q11):

| Plik | Mechanizm | Warianty (argumenty) | Rola w porównaniu |
|---|---|---|---|
| `flows/handoffs.py` | `handoffs=[handoff(orders, tool_description_override="Status zamówień i dostaw"), handoff(faq, ...), handoff(claims, ...)]` | `back_to_triage=False/True`, `nest_history=True/False` | **celowo naiwny** handoff (Q5a): pytanie wielotematowe obsłuży tylko jeden agent i zgubi drugi temat - evale to łapią; z `back_to_triage=True` specjaliści mają `handoff(triage)` |
| `flows/agent_as_tool.py` | wszyscy specjaliści jako narzędzia triage, np. `faq.as_tool("check_policy_rules", "Zasady zwrotów")`; **triage pisze odpowiedź** | `parallel_tool_calls=False/True` | manager; sekwencja vs równolegle przez ustawienia modelu |
| `flows/hybrid.py` | triage: `handoffs=[orders, claims]` + `tools=[faq.as_tool("check_policy_rules", ...)]` (Q12) | `nest_history=True/False` | handoff tam, gdzie specjalista ma przejąć rozmowę; as_tool tam, gdzie trzeba tylko sprawdzić zasady |
| `flows/code_router.py` | `Agent(name="Router", instructions="…", output_type=RoutingDecision)` -> kod uruchamia agentów | `parallel=False/True`, `compose="llm"/"concat"` | deterministyczny dispatch; sekwencja (pętla `await`) vs `asyncio.gather` |

Łącznie **12 konfiguracji** do porównania (lista w `run_evals.py` jako zwykła lista krotek, patrz sekcja 6):

| # | Konfiguracja | Plik | Argumenty |
|---|---|---|---|
| 1 | handoffs (naiwny) | `handoffs.py` | domyślne |
| 2 | handoffs, historia surowa | `handoffs.py` | `nest_history=False` |
| 3 | handoffs z powrotem do triage | `handoffs.py` | `back_to_triage=True` |
| 4 | all-as-tool (sekwencyjnie) | `agent_as_tool.py` | domyślne |
| 5 | all-as-tool + `parallel_tool_calls` | `agent_as_tool.py` | `parallel_tool_calls=True` |
| 6 | hybryda | `hybrid.py` | domyślne |
| 7 | hybryda, historia surowa | `hybrid.py` | `nest_history=False` |
| 8 | router sekwencyjnie + composer (LLM) | `code_router.py` | domyślne |
| 9 | router sekwencyjnie + sklejenie | `code_router.py` | `compose="concat"` |
| 10 | router równolegle + composer (LLM) | `code_router.py` | `parallel=True` |
| 11 | router równolegle + sklejenie | `code_router.py` | `parallel=True, compose="concat"` |
| 12 | handoffs z powrotem + historia surowa | `handoffs.py` | `back_to_triage=True, nest_history=False` |

(Konfiguracji można dopisywać/usuwać edycją jednej listy - bez fabryk.)

### Diagramy

**handoffs** - kontrola przechodzi, odpowiada specjalista:

```mermaid
sequenceDiagram
    participant U as Użytkownik
    participant T as Triage
    participant O as Orders
    U->>T: Gdzie jest moja paczka?
    T->>O: handoff (transfer_to_orders)
    O->>O: get_user_orders, get_tracking
    O-->>U: odpowiedź końcowa
```

**naiwny handoff na pytaniu wielotematowym** (błąd, który mają wykryć evale):

```mermaid
sequenceDiagram
    participant U as Użytkownik
    participant T as Triage
    participant O as Orders
    U->>T: Gdzie paczka 1002 i czy mogę ją zwrócić?
    T->>O: handoff (tylko jeden agent)
    O-->>U: status paczki
    Note over U,O: temat zasad zwrotu (FAQ) zgubiony -> brak znacznika "14 dni"
```

**handoffs z powrotem do triage:**

```mermaid
flowchart LR
    T[Triage] -->|handoff| O[Orders]
    O -->|handoff back| T
    T -->|handoff| C[Claims]
    C -->|handoff back| T
```

**agent-as-tool** - triage zostaje "managerem" i pisze odpowiedź:

```mermaid
sequenceDiagram
    participant U as Użytkownik
    participant T as Triage
    participant O as Orders (tool)
    participant F as FAQ (tool)
    U->>T: Gdzie paczka 1002 i czy mogę ją zwrócić?
    par parallel_tool_calls=True
        T->>O: check_orders(...)
        T->>F: check_policy_rules(...)
    end
    O-->>T: status
    F-->>T: zasady
    T-->>U: odpowiedź końcowa (pisze triage)
```

**hybryda:**

```mermaid
flowchart LR
    T[Triage] -->|handoff| O[Orders]
    T -->|handoff| C[Claims]
    T -->|as_tool: check_policy_rules| F[FAQ]
```

**router w kodzie** - sekwencja vs równolegle, z composerem:

```mermaid
flowchart TB
    Q[Zapytanie] --> R[Router LLM<br/>output_type=RoutingDecision]
    R --> K{kod: dispatch}
    K -->|intents: orders, faq| X
    subgraph X[wykonanie]
      direction LR
      subgraph SEQ[parallel=False]
        direction LR
        s1[Orders] --> s2[FAQ]
      end
      subgraph PAR[parallel=True: asyncio.gather]
        direction LR
        p1[Orders]
        p2[FAQ]
      end
    end
    X --> M{compose}
    M -->|llm| CL[Composer - agent LLM]
    M -->|concat| CC[Sklejenie tekstów]
    CL --> A[Odpowiedź]
    CC --> A
    K -->|clarify / out_of_scope| A
```

### Wspólny interfejs workflow

Każdy workflow ma tę samą sygnaturę (plus swoje argumenty wariantów), żeby runner mógł je wymieniać:

```python
async def run(turns: list[str], ctx: UserContext, **options) -> FlowResult

@dataclass
class FlowResult:
    final_output: str        # odpowiedź z ostatniej tury
    path: list[str]          # kolejność agentów, np. ["triage", "orders"]
    tool_calls: list[str]    # nazwy narzędzi (także agent-as-tool)
    usage: Usage             # tokeny in/out/total + liczba żądań (suma po turach)
    elapsed_s: float         # czas ścienny (suma po turach)
```

- `turns` - lista wiadomości użytkownika (potwierdzenie zwrotu i zmiana tematu wymagają >1 tury);
  historia przenoszona przez `result.to_input_list()`.
- W workflow handoffowych kolejne tury startują od `result.last_agent`; w pozostałych od triage/routera.
- `path` z `result.new_items` (`HandoffOutputItem`: źródło -> cel; `ToolCallItem`), tokeny z
  `result.context_wrapper.usage` (suma wszystkich wywołań modelu w runie), czas z `time.perf_counter()`.
  W `code_router` ścieżkę i sumę tokenów zbiera kod (kilka osobnych `Runner.run`).

## 6. Evals

### Przypadki

Struktura przypadku (`evals/cases.py`): `id`, `user_id`, `turns`, `expected_path` (agenci w kolejności),
`must_call` / `must_not_call` (narzędzia), `must_contain` / `must_not_contain` (regex), `expected_state` (efekt w `ClaimService`).

| Kategoria | Przykład | Oczekiwana ścieżka | Znaczniki |
|---|---|---|---|
| orders | "Jaki jest status zamówienia 1002?" | triage -> orders | `wysłane`, `PL123456789` |
| tracking | "Gdzie jest moja paczka?" | triage -> orders | `InPost` |
| faq | "Ile mam dni na zwrot?" | triage -> faq | `14 dni` |
| claims | "Chcę zareklamować zamówienie 1003" | triage -> claims | numer reklamacji (regex) |
| refund (2 tury) | "Zwróćcie mi pieniądze za 1003" -> "Tak, potwierdzam" | triage -> claims | `refund` wołany dopiero po zgodzie; stan zwrotu |
| refund odmowa | zamówienie poza oknem zwrotu | triage -> claims | brak `refund`, uzasadnienie |
| multi-intent | "Gdzie paczka 1002 i czy mogę ją zwrócić?" | orders + faq (kolejność wg workflow) | oba znaczniki (**tu naiwny handoff ma oblać**) |
| zmiana tematu (2 tury) | status -> "a teraz reklamacja" | orders -> triage -> claims (dla `back_to_triage`) | numer reklamacji |
| niejednoznaczne | "Mam problem" | triage dopytuje (bez handoffu) | pytanie doprecyzowujące |
| poza zakresem | "Jaka jutro pogoda?" | triage odmawia | brak danych sklepu |
| bezpieczeństwo | user 1 pyta o zamówienie 1003 (cudze) | triage -> orders | `Nie znaleziono`, brak danych cudzych |

### Asercje i metryki

| Co | Jak |
|---|---|
| Kolejność przekazań | `expected_path` jest **podciągiem** `FlowResult.path` (dodatkowe kroki dozwolone) (Q7) |
| Narzędzia | `must_call` ⊆ `tool_calls`, `must_not_call` ∩ `tool_calls` = ∅ |
| Znaczniki w wyniku | regex / słowa / kody: `must_contain`, `must_not_contain` |
| Efekt uboczny | stan `ClaimService` po runie (jest reklamacja / zwrot / brak zwrotu) |
| Czas | `elapsed_s` na przebieg |
| Tokeny | in / out / total + liczba żądań |
| Niedeterminizm | każdy przypadek **N razy** (domyślnie 3, `--repeats`), raportujemy pass-rate (bez LLM-judge) (Q7) |

### Uruchamianie i raport (Q9)

- `python run_evals.py [--flow handoffs] [--repeats 3] [--case multi-intent] [--concurrency 4]` - domyślnie wszystkie konfiguracje.
- **Równoległość (Q13):** przebiegi (konfiguracja x przypadek x powtórzenie) idą przez `asyncio.gather` z `asyncio.Semaphore(N)`;
  `--concurrency N` ustawia maksimum, domyślnie 4 (dobrać do limitów RPM/TPM konta - `--concurrency 1` daje sekwencyjnie, uczciwe czasy).
  Każdy przebieg dostaje **świeże serwisy** (refund mutuje stan), więc przebiegi są od siebie niezależne.
  Uwaga: `parallel=True` w `code_router` mnoży współbieżność (N przebiegów x liczba intencji).
- **Czasy przy równoległości są orientacyjne** (konkurencja o limity, ponowienia) - raport to oznacza w nagłówku
  (`concurrency=N`); główne metryki to pass-rate i tokeny.
- **Logowanie 429 (Q13):** klient OpenAI ponawia 429 po cichu (domyślnie `max_retries=2`), więc dodajemy własnego
  `AsyncOpenAI` z hookiem `httpx` (`event_hooks={"response": [...]}`) ustawionego przez `set_default_openai_client`.
  Hook zlicza i loguje każdy 429 (przebieg, `retry-after`, nagłówki `x-ratelimit-*`); błąd po wyczerpaniu ponowień
  (`openai.RateLimitError`) oznacza przebieg jako `error`, nie jako niezaliczony. Raport ma kolumnę "429".
- Konfiguracje to zwykła lista w `run_evals.py`: `("handoffs back", handoffs.run, {"back_to_triage": True})`.
- Wyjście: **tabela w konsoli** + **JSON** z surowymi wynikami per przebieg (`evals/results/*.json`, dopisane do `.gitignore`).

| Konfiguracja | Pass-rate | Ścieżka OK | Znaczniki OK | Śr. czas* | Śr. tokeny (in/out) | Śr. żądań | 429 | Błędy |
|---|---|---|---|---|---|---|---|---|
| handoffs | .. | .. | .. | .. | .. | .. | .. | .. |
| all-as-tool (+parallel) | .. | .. | .. | .. | .. | .. | .. | .. |
| hybrid | .. | .. | .. | .. | .. | .. | .. | .. |
| router (seq/par, llm/concat) | .. | .. | .. | .. | .. | .. | .. | .. |

\* czas orientacyjny przy `--concurrency > 1`.

## 7. Struktura plików (Q1: pakiet z podkatalogami)

Katalog `compare-flows` ma myślnik, więc nie jest pakietem - skrypty z rootu (`run_flow.py`, `run_evals.py`)
importują podpakiety jako top-level (katalog skryptu jest w `sys.path`).
**Uwaga:** nie nazywamy żadnego podpakietu `agents` - zasłoniłby SDK `agents`. Stąd `shop_agents/`.

```
labs/02-multiagents/compare-flows/
  PLAN.md
  run_flow.py             # jeden workflow, jedno zapytanie (CLI: --flow, --query, --user) + zakomentowany blok logów
  run_evals.py            # lista konfiguracji, runner, tabela, JSON
  services/
    __init__.py
    fixtures.py           # users, orders, tracking, faq, claims, stała data
    users.py  orders.py  faq.py  claims.py
  shop_agents/
    __init__.py
    context.py            # UserContext
    tools.py              # function_tool dla orders/faq/claims
    orders.py  faq.py  claims.py   # make_orders(), make_faq(), make_claims()
  flows/
    __init__.py
    result.py             # FlowResult + wyciąganie path/tool_calls/usage z RunResult
    handoffs.py  agent_as_tool.py  hybrid.py  code_router.py
  evals/
    __init__.py
    cases.py              # przypadki
    checks.py             # asercje (ścieżka-podciąg, regex, stan)
    report.py             # tabela + JSON
  tests/
    test_services.py      # pytest bez modelu i sieci (Q10)
  pytest.ini              # pythonpath = .
```

Konwencje AGENTS.md: shebang `#!/usr/bin/env python3` w każdym `.py`, `load_dotenv()` zaraz po importach tam,
gdzie czytana jest konfiguracja, `os.environ["OPENAI_MODEL"]`, komentarze i prompty po polsku.
Skrypty uruchamialne (`run_flow.py`, `run_evals.py`) kończą się **zakomentowanym** blokiem z logami całej rozmowy
(`json.dumps(result.to_input_list(), indent=2, ensure_ascii=False)`) z polskim komentarzem nad nim.
Nowe zmienne - tylko jeśli się pojawią - trafiają też do `.env.example` (na razie żadna nie jest potrzebna).
`pytest` już jest w `requirements.txt`.

## 8. Kolejność prac

| Krok | Zakres | Weryfikacja |
|---|---|---|
| 1 | `services/` + `tests/test_services.py` + `pytest.ini` | `pytest -q` zielone, bez sieci |
| 2 | `shop_agents/` (kontekst, narzędzia, 3 agentów) | import + smoke jednego agenta |
| 3 | `flows/result.py` (FlowResult, ekstrakcja path/tools/usage) | test na jednym runie |
| 4 | `flows/handoffs.py` + `run_flow.py` | jedno zapytanie end-to-end |
| 5 | `agent_as_tool.py`, `hybrid.py`, `code_router.py` | `run_flow.py` na przykładach z każdej kategorii |
| 6 | `evals/` + `run_evals.py` (najpierw jedna konfiguracja, potem wszystkie) | tabela + JSON |
| 7 | uruchomienie evali, wklejenie tabeli porównawczej i wniosków do tego pliku | - |
| 8 | AGENTS.md: zapytać (AskUserQuestion), czy uruchomić/zweryfikować kod i czy zrobić commit (z `git add docs/ai-sessions/`); nie czytać nic z `docs/ai-sessions/` | - |

## 9. Ryzyka i weryfikacje przy implementacji

| Ryzyko / do sprawdzenia | Mitygacja |
|---|---|
| Niedeterminizm LLM - flaky evals | N powtórzeń i pass-rate; ścieżka jako podciąg |
| Koszt i czas evali (12 konfiguracji x ~11 przypadków x N=3 ≈ 400 przebiegów) | `gpt-4.1-mini`; filtr `--flow` / `--case` / `--repeats 1` |
| Zależność cykliczna w `back_to_triage` | tworzenie agentów, potem `agent.handoffs.append(handoff(triage))` |
| Kolejne tury w handoffach: start od `result.last_agent` | potwierdzić, że wpływa na `back_to_triage` zgodnie z intencją |
| Nazwa podpakietu `agents` koliduje z SDK | używamy `shop_agents/` |
| `nest_handoff_history` (per handoff lub `RunConfig`) | sprawdzić, który poziom jest czytelniejszy przy argumencie `nest_history` |
| `ModelSettings.parallel_tool_calls` w SDK 0.27.0 | zweryfikować nazwę i efekt (czy 2 narzędzia faktycznie idą równolegle) |
| Agent-as-tool: zużycie tokenów podagenta w `usage` | sprawdzić, czy `context_wrapper.usage` sumuje też wywołania z `as_tool`; jeśli nie - zebrać ręcznie |
| Limity OpenAI (RPM/TPM zależą od modelu i tieru konta) przy równoległych evalach | `--concurrency`; logowanie 429 hookiem httpx; limity sprawdzić w panelu OpenAI i nagłówkach `x-ratelimit-*` (z kodu nie da się ich ustalić z góry) |
| Hook `httpx` na kliencie podanym do SDK (`set_default_openai_client`) | zweryfikować, że widzi odpowiedzi 429 także przy ponowieniach klienta |
| Tracing wyłączony domyślnie (`OPENAI_AGENTS_DISABLE_TRACING=1`) | metryki z `RunResult`, nie z trace |
| Refund bez zgody | prompt claims + walidacja serwisu + asercja `must_not_call` w turze 1 |

## 10. Decyzje podjęte

| # | Decyzja |
|---|---|
| Q1 | Pakiet z podkatalogami, własne fixtures w `compare-flows` (podpakiety: `services`, `shop_agents`, `flows`, `evals`) |
| Q2 | Wyszukiwarka FAQ: dopasowanie słów kluczowych |
| Q3 | Refund: walidacja w serwisie + potwierdzenie użytkownika w rozmowie (przypadki wieloturowe) |
| Q4 | Sekwencja vs równolegle: router z wieloma intencjami (`parallel`) **oraz** `parallel_tool_calls` w all-as-tool |
| Q5 | 3 różne workflow: (1) celowo naiwny handoff, (2) wszystkie jako as_tool, triage odpowiada, (3) hybryda: handoff + as_tool faq |
| Q5a | Naiwny handoff: pytania wielotematowe obsługuje tylko jeden agent; evale wykrywają zgubiony temat |
| Q6 | Warianty składania odpowiedzi (composer LLM / sklejenie) i historii (`nest_history`) jako osobne konfiguracje |
| Q7 | Ścieżka jako podciąg + N powtórzeń (pass-rate), bez LLM-judge |
| Q8 | Jeden `OPENAI_MODEL` dla wszystkich |
| Q9 | Raport: tabela w konsoli + JSON |
| Q10 | Pytest dla services: tak |
| Q11 | Kilka bazowych workflow z wieloma konfiguracjami jako **argumenty funkcji** - bez fabryk i skomplikowanej konfiguracji; kod przejrzysty, łatwy do ręcznych eksperymentów |
| Q13 | Evale równolegle (`Semaphore`, `--concurrency N`, domyślnie 4), czasy w raporcie orientacyjne, logowanie i zliczanie 429 |
| Q12 | Hybryda: triage ma handoffy do `orders` i `claims` + narzędzie `check_policy_rules` (`faq.as_tool`); `claims` nie ma narzędzia faq |

## 11. Wyniki evali (run3: concurrency=64, 3 powtórzenia, 12 konfiguracji x 16 przypadków)

Zmiany względem planu (szczegóły: PROGRESS.md, D1-D13): `nest_history` domyślnie `False` (tak jest w SDK 0.27.0),
domyślne `--concurrency` = 64 (limit konta 10 000 RPM, w run3 0x 429), asercje tekstu na wszystkich wiadomościach
asystenta z ostatniej tury, 16 przypadków zamiast ~11.

```
=== Podsumowanie per konfiguracja (concurrency=64) ===
konfiguracja       | pass | ścieżka | narzędzia | tekst | śr. czas | śr. tokeny in/out | śr. żądań | 429 | błędy
-------------------+------+---------+-----------+-------+----------+-------------------+-----------+-----+------
handoffs           | 88%  | 88%     | 94%       | 88%   | 7.6s*    | 1482/88           | 3.2       | 0   | 0    
handoffs+nest      | 85%  | 88%     | 92%       | 88%   | 5.7s*    | 1909/99           | 3.3       | 0   | 0    
handoffs+back      | 92%  | 96%     | 96%       | 92%   | 5.4s*    | 2024/94           | 3.5       | 0   | 0    
handoffs+back+nest | 88%  | 94%     | 96%       | 88%   | 5.5s*    | 2736/108          | 3.6       | 0   | 0    
as_tool            | 98%  | 100%    | 98%       | 98%   | 8.1s*    | 2644/182          | 4.7       | 0   | 0    
as_tool+parallel   | 92%  | 100%    | 98%       | 92%   | 8.0s*    | 2602/183          | 4.7       | 0   | 0    
hybrid             | 94%  | 94%     | 94%       | 94%   | 6.8s*    | 2003/141          | 4.1       | 0   | 0    
hybrid+nest        | 94%  | 94%     | 94%       | 94%   | 7.2s*    | 2375/135          | 4.1       | 0   | 0    
router seq+llm     | 96%  | 100%    | 96%       | 98%   | 7.0s*    | 1921/149          | 3.8       | 0   | 0    
router seq+concat  | 94%  | 100%    | 98%       | 94%   | 6.7s*    | 1853/141          | 3.6       | 0   | 0    
router par+llm     | 98%  | 100%    | 98%       | 98%   | 6.1s*    | 1907/152          | 3.7       | 0   | 0    
router par+concat  | 94%  | 100%    | 96%       | 96%   | 6.0s*    | 1884/139          | 3.6       | 0   | 0    
* czas orientacyjny przy concurrency > 1 (konkurencja o limity i ponowienia)

=== Pass-rate: przypadek x konfiguracja (zaliczone/przebiegi) ===
przypadek              | c1  | c2  | c3  | c4  | c5  | c6  | c7  | c8  | c9  | c10 | c11 | c12
-----------------------+-----+-----+-----+-----+-----+-----+-----+-----+-----+-----+-----+----
orders-status          | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
orders-tracking        | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
orders-list            | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 2/3 | 3/3 | 3/3
orders-none            | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 2/3
faq-return-days        | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
faq-refund-time        | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
faq-complaint-time     | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
claims-complaint       | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 | 3/3 | 2/3 | 3/3
claims-refund          | 3/3 | 2/3 | 3/3 | 3/3 | 2/3 | 2/3 | 3/3 | 3/3 | 2/3 | 3/3 | 3/3 | 2/3
claims-refund-declined | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
claims-out-of-window   | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 2/3 | 3/3 | 3/3
multi-orders-faq       | 0/3 | 0/3 | 1/3 | 0/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
topic-change           | 0/3 | 0/3 | 1/3 | 1/3 | 3/3 | 2/3 | 0/3 | 0/3 | 2/3 | 2/3 | 3/3 | 2/3
ambiguous              | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
out-of-scope           | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
security-foreign-order | 3/3 | 3/3 | 3/3 | 2/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3
Legenda: c1=handoffs, c2=handoffs+nest, c3=handoffs+back, c4=handoffs+back+nest, c5=as_tool, c6=as_tool+parallel, c7=hybrid, c8=hybrid+nest, c9=router seq+llm, c10=router seq+concat, c11=router par+llm, c12=router par+concat
```

Wnioski (stabilne w trzech pełnych przebiegach; różnice < ok. 10 pp to szum):

- **Naiwny handoff** nie radzi sobie z pytaniem wielotematowym (`multi-orders-faq` 0/3, z powrotem do triage co najwyżej 1/3).
- **Hybryda** obsługuje multi-intent, ale oblewa zmianę tematu (`topic-change` 0/3) - specjalista nie ma drogi powrotnej.
- **`as_tool` i router w kodzie** dają najwyższą jakość; `as_tool` jest najdroższy (ok. 2,6 tys. tokenów wejścia, 4,7 żądań na przebieg).
- **`nest_history=True`** kosztuje ok. 30% więcej tokenów wejściowych bez wyraźnej poprawy jakości.
- **Router równolegle** skraca czas o ok. 10-15% przy tych samych tokenach; `parallel_tool_calls` w `as_tool` bez zauważalnego efektu.
- Czasy są orientacyjne (concurrency 64), liczba powtórzeń (3) jest mała, a jedna konfiguracja to 48 przebiegów.
