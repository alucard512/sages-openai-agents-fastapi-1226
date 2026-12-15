# Postęp realizacji `compare-flows`

Legenda: ⬜ do zrobienia · 🔄 w toku · ✅ zrobione · ⚠️ zrobione z uwagami · ❌ zablokowane (patrz problemy)

## Kroki (wg PLAN.md sekcja 8)

| # | Krok | Status | Uwagi |
|---|---|---|---|
| 1 | `services/` + `tests/test_services.py` + `pytest.ini` | ✅ | 11 testów pytest zielone |
| 2 | `shop_agents/` (kontekst, narzędzia, agenci) | ✅ | narzędzia zapisują wywołania w `ctx.calls` |
| 3 | `flows/result.py` (FlowResult, ekstrakcja path/tools/usage) | ✅ | wspólna pętla tur `run_turns` |
| 4 | `flows/handoffs.py` + `run_flow.py` | ✅ | smoke: orders, multi-intent (naiwny gubi temat), back_to_triage, refund 2 tury |
| 5a | `flows/agent_as_tool.py` | ✅ | smoke OK, w tym `parallel_tool_calls` |
| 5b | `flows/hybrid.py` | ✅ | smoke OK |
| 5c | `flows/code_router.py` | ✅ | smoke OK (sekwencja i równolegle) |
| 6 | `evals/` + `run_evals.py` (współbieżność, hook 429, tabela, JSON) | ✅ | 16 przypadków, 12 konfiguracji; smoke handoffs: 0x 429 przy concurrency 8 |
| 7 | Uruchomienie evali, wyniki i wnioski | ✅ | run3 (N=64): 576 przebiegów w 91 s, 0 błędów, 0x 429; wnioski niżej i w PLAN.md sekcja 11 |
| 8 | Commit (pytanie do użytkownika wg AGENTS.md) | ✅ | użytkownik wybrał: lab + .gitignore + docs/ai-sessions/ + docs/rate-limit.md |

## Decyzje podjęte w trakcie

| # | Kontekst | Decyzja (moja najlepsza) | Powód |
|---|---|---|---|
| D1 | `nest_handoff_history` w SDK 0.27.0 jest domyślnie `False` (plan zakładał odwrotnie) | argument `nest_history` domyślnie `False` (= domyślne SDK), wariant `nest_history=True` w konfiguracjach "+nest" | zgodność z SDK; warianty 2 i 7 z PLAN.md zamieniają się znaczeniem |
| D2 | Narzędzia wewnątrz agenta-narzędzia (`as_tool`) nie są widoczne w `new_items` zewnętrznego runu | każde narzędzie dopisuje swoją nazwę do `ctx.calls`; `FlowResult.tool_calls` = narzędzia zewnętrzne `as_tool` + `ctx.calls` | asercje `must_call` / `must_not_call` działają tak samo w każdym workflow |
| D3 | Ścieżka w `as_tool` (triage nie "przekazuje") | ścieżka = `triage -> orders -> faq` wg kolejności wywołań narzędzi-agentów | wspólny format ścieżki dla evali (podciąg specjalistów) |
| D4 | Kolejność w pytaniach wielotematowych różni się między workflow (hybryda: faq przed orders) | przypadek ma flagę `ordered`; multi-intent sprawdza obecność agentów bez kolejności | uczciwe porównanie - kolejność wynika z architektury |
| D5 | `code_router`: jedna odpowiedź specjalisty | composer (LLM) wywoływany tylko przy >= 2 odpowiedziach | nie dopłacamy tokenów za nic |
| D6 | Zadania routera | `RoutingDecision.tasks: list[Task(agent, question)]` + `reply` dla dopytania/odmowy | router przepisuje pytanie jako samodzielne zadanie dla specjalisty |
| D8 | Asercje tekstu na `final_output` (tylko ostatnia wiadomość) karały handoffy z powrotem | asercje tekstu sprawdzają `visible_text` = wszystkie wiadomości asystenta z ostatniej tury | użytkownik widzi cały łańcuch wiadomości |
| D9 | Granica faq/claims w promptach triage/routera ("ile trwa zwrot środków" trafiało do claims) | triage: faq = zasady i terminy, claims = tylko gdy klient chce coś zgłosić/wykonać | poprawka promptu, nie workflow |
| D10 | Kilka asercji tekstowych było zbyt sztywnych (np. wymagane słowo "InPost", "Nie znaleziono") | regexy z alternatywami | porażki wynikały z asercji, nie z workflow |
| D11 | Concurrency | run1/run2: 8; po decyzji użytkownika (limit konta 10 000 RPM) domyślnie **64**; run3 przy N=64: 0x 429 | krótszy czas (430 s -> 91 s); czasy w raporcie orientacyjne |
| D12 | Poprawki po run1/run2 | prompt triage w `as_tool` (nie dopytuje o potwierdzenie reklamacji), regex asercji security ("Nie mogę znaleźć") | porażki wynikały z promptu/asercji, nie z mechanizmu workflow |
| D13 | Historia przebiegów | run1 i run2 (N=8) oraz przerwany run3 (N=8) zostają w `evals/results/` jako logi; wynik końcowy = run3 (N=64) | porównanie szumu między przebiegami |
| D7 | Refund: potwierdzenie w kolejnej turze | claims prosi o zgodę po `create_claim`; potwierdzenie może też przyjść w treści zadania (as_tool/router) | specjalista w as_tool/router nie widzi rozmowy |

## Problemy

| # | Problem | Próby | Status | Rozwiązanie / obejście |
|---|---|---|---|---|
| P1 | Listowanie procesów (PowerShell) zablokowane przez klasyfikator uprawnień przy sprawdzaniu osieroconego procesu po zatrzymaniu run3 | 1 | ✅ obejście | sprawdziłem, że log nie przyrasta (342 linie przed i po 15 s) - bez obchodzenia blokady |
| P2 | Zmienność LLM między przebiegami (48 przebiegów na konfigurację) | run1, run2, run3 | ⚠️ znane ograniczenie | różnice < ok. 10 pp traktować jako szum; stabilne wnioski poniżej |

## Log

- Smoke testy ręczne (`run_flow.py`) na każdym workflow przed evalami; 11 testów pytest zielone.
- Pełne przebiegi: run1 i run2 (N=8, ~430 s), run3 końcowy (N=64, 91 s). 429: 0 we wszystkich pełnych przebiegach.
- Nierozwiązane/niezbadane: sporadyczne porażki `claims-refund` (2/3) w kilku konfiguracjach - nie analizowałem każdej przyczyny.

## Wyniki końcowe (run3, concurrency=64, 3 powtórzenia)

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

### Wnioski (stabilne w run1-run3)

| Obserwacja | Dane |
|---|---|
| Naiwny handoff gubi drugi temat | `multi-orders-faq`: 0/3 w c1, c2, c4 i 1/3 w c3 w każdym z 3 przebiegów; pozostałe workflow 3/3 |
| Zmiana tematu w trakcie rozmowy | `topic-change`: hybryda 0/3 w każdym przebiegu (specjalista nie ma drogi powrotnej do triage); handoffy z powrotem 1/3; `as_tool` i router 2-3/3 |
| Najwyższa jakość | `as_tool` (90-98%) i router (92-100%) - ale `as_tool` zużywa najwięcej: 2644/182 tokenów i 4,7 żądań na przebieg vs handoffs 1482/88 i 3,2 żądania |
| `nest_history=True` | +ok. 30% tokenów wejściowych (1482 -> 1909; 2024 -> 2736), bez wyraźnej poprawy jakości |
| `parallel_tool_calls` w `as_tool` | brak zauważalnej różnicy czasu (8,1 s vs 8,0 s) i jakości (w granicach szumu) |
| Router równolegle vs sekwencyjnie | ok. 10-15% krótszy czas (6,1 s vs 7,0 s z composerem; 6,0 s vs 6,7 s ze sklejeniem), te same tokeny |
| Composer LLM vs sklejenie | brak wyraźnej różnicy jakości; composer dodaje wywołanie modelu tylko przy >= 2 odpowiedziach |
| Szum pomiaru | ta sama konfiguracja potrafi różnić się o 8-10 pp między przebiegami (np. `as_tool`: 90%, 92%, 98%) |
| Limity | N=64: 576 przebiegów w 91 s (ok. 1,4 tys. żądań/min), 0 odpowiedzi 429 przy limicie 10 000 RPM |
