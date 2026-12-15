# 04. Reklamacje: maszyna stanów

Reklamacje i zwroty to **trwały graf stanów** w SQLite (`claims` + dziennik `claim_events`). Zgłoszenie przechodzi
przez automatyczne review, a niełatwe przypadki zatrzymuje **bramka człowieka**.

## Stany i przejścia

Identyfikatory stanów w DB/API są angielskie, polskie etykiety dodaje UI i pole `status_label`.

```mermaid
stateDiagram-v2
    [*] --> received: create_claim (klient)
    received --> auto_review: zadanie w tle startuje review
    auto_review --> accepted: reguły OK (łatwy zwrot)
    auto_review --> awaiting_human_review: rekomendacja agenta reviewer
    awaiting_human_review --> under_review: take_claim (pracownik)
    under_review --> accepted: decide accept
    under_review --> rejected: decide reject (powód wymagany)
    accepted --> [*]
    rejected --> [*]
```

| Stan | Etykieta UI | Znaczenie |
|---|---|---|
| `received` | przyjęte | zgłoszenie zapisane, review jeszcze nie ruszyło |
| `auto_review` | automatyczne review | trwa ocena (reguły, potem agent `reviewer`) |
| `awaiting_human_review` | oczekuje na pracownika | **bramka**: rekomendacja gotowa, czeka na człowieka |
| `under_review` | rozpatrywane przez pracownika | zgłoszenie przejęte i przypisane (`assignee_id`) |
| `accepted` | zaakceptowane | stan końcowy; dla `zwrot` z automatycznym zwrotem pieniędzy |
| `rejected` | odrzucone | stan końcowy; `decision_reason` wymagany |

### Tabela dozwolonych przejść

| Z | Do | Kto | Warunek | Efekt uboczny |
|---|---|---|---|---|
| (nowe) | `received` | klient (`create_claim`) | własne zamówienie, dostarczone, w terminie, brak duplikatu | zdarzenie `user:<id>` |
| `received` | `auto_review` | system | start zadania w tle | zdarzenie |
| `auto_review` | `accepted` | `system:rules` | zwrot + okno 14 dni + kwota <= 200 zł | **auto-refund**, powiadomienie |
| `auto_review` | `awaiting_human_review` | `agent:reviewer` | pozostałe przypadki (w tym każda reklamacja) | zapis rekomendacji |
| `awaiting_human_review` | `under_review` | pracownik (`take`) | `claims:review` | `assignee_id` = pracownik |
| `under_review` | `accepted` | pracownik (`decide accept`) | **tylko przypisany pracownik** | auto-refund dla `zwrot`, powiadomienie |
| `under_review` | `rejected` | pracownik (`decide reject`) | tylko przypisany, `reason` niepusty | powiadomienie |

Każde inne przejście kończy się `ClaimError("conflict")`, np. `awaiting_human_review -> accepted`,
`accepted -> rejected` albo decyzja `e2` o zgłoszeniu przejętym przez `e1`.

## Jeden punkt zmiany stanu

`ClaimService.transition(claim_id, to, who, note, **fields)`:

```mermaid
flowchart LR
    A[wywołanie transition] --> B[BEGIN IMMEDIATE]
    B --> C{przejście w tabeli<br/>TRANSITIONS?}
    C -->|nie| E[ClaimError conflict<br/>rollback]
    C -->|tak| D[UPDATE claims<br/>stan + pola]
    D --> F[INSERT claim_events]
    F --> G{accepted lub rejected?}
    G -->|tak| H[INSERT notifications]
    G -->|nie| I[COMMIT]
    H --> I
```

Stan, zdarzenie i powiadomienie zapisują się w **jednej transakcji**. Tabela `TRANSITIONS` w `services/claims.py`
jest jedynym miejscem, które mówi, co wolno. Dozwolone dodatkowe kolumny: `assignee_id`, `decision_reason`,
`recommendation_json`, `refunded`.

## Auto-review w tle

```mermaid
flowchart TB
    S[run_auto_review claim_id] --> ST{status}
    ST -->|received| A1[start_auto_review<br/>received -> auto_review]
    ST -->|auto_review| A2[kontynuuj - ponowienie po błędzie]
    ST -->|inny| X[koniec - już przetworzone]
    A1 --> R
    A2 --> R
    R{check_auto_accept<br/>zwrot, okno 14 dni, kwota <= 200 zł}
    R -->|tak| AC[auto_accept<br/>accepted + refund + powiadomienie]
    R -->|nie| LLM[agent reviewer<br/>rekomendacja accept / reject / unclear]
    LLM --> G[to_human_gate<br/>awaiting_human_review<br/>+ flaga z powodem, dla którego reguły nie wystarczyły]
    S -.->|wyjątek| ERR[log_review_error<br/>zostaje w auto_review]
```

- Uruchamia się jako `BackgroundTask` po turze, w której powstało zgłoszenie (`ctx.new_claims`).
- Błąd (np. limit API) zapisuje zdarzenie `błąd: ...` i zostawia zgłoszenie w `auto_review`.
  `lifespan` przy starcie serwera wywołuje `resume_unfinished()` dla zgłoszeń w `received` / `auto_review`.
- Reguły nie czytają modelu. LLM jest wołany tylko dla zgłoszeń, których reguły nie przepuściły.

### Przykłady z danych demo (data odniesienia: 2026-12-15)

| Zamówienie | Rodzaj | Kwota | Wynik |
|---|---|---|---|
| 1006 (u1, dostarczone 3 dni temu) | zwrot | 159 zł | `accepted` od razu, refund 159 zł |
| 1003 (u2, dostarczone 5 dni temu) | zwrot | 899 zł | `awaiting_human_review` (kwota > 200 zł) |
| 1006 / 1004 | reklamacja | - | zawsze `awaiting_human_review` |
| 1004 (u2, dostarczone 56 dni temu) | zwrot | - | odrzucone przy tworzeniu (poza oknem 14 dni) |

Walidacje przy tworzeniu (przed zapisem): własność zamówienia, status `dostarczone`, termin (zwrot 14 dni,
reklamacja 730 dni), brak duplikatu (`user_id`, `order_id`, `kind`).

## Refund

Nie ma narzędzia "zwróć pieniądze" dla klienta ani dla modelu. Zwrot jest **efektem przejścia** do `accepted`
dla zgłoszenia typu `zwrot` (`_accept()` ustawia `refunded` = kwota zamówienia i dopisuje `auto-refund` do zdarzenia).

## Powiadomienia klienta

```mermaid
sequenceDiagram
    participant E as Pracownik
    participant CS as ClaimService
    participant D as notifications
    participant K as Klient (następna tura)
    participant A as app.py (SSE)
    participant M as Model

    E->>CS: decide reject, reason
    CS->>D: INSERT notifications (delivered_at NULL)<br/>w tej samej transakcji co zmiana stanu
    Note over K: klient pisze dowolną wiadomość
    K->>A: POST /stream
    A->>D: pending_notifications(user_id)
    A-->>K: SSE notification (deterministycznie, przed odpowiedzią)
    A->>M: instrukcje z blokiem "WAŻNE - poinformuj..." (dodatkowa podpowiedź)
    M-->>K: odpowiedź
    A->>D: finish_turn: delivered_at = now
```

Dlaczego dwa kanały: test na żywym modelu pokazał, że sama instrukcja nie wystarcza. `gpt-4.1-mini` pomijał
powiadomienie przy niezwiązanym pytaniu. Dlatego doręczenie jest **deterministyczne** (zdarzenie `notification`
i pole `notifications` w odpowiedzi JSON), a instrukcja jedynie prosi model, by też o tym wspomniał.

Ograniczenia: powiadomienie pojawia się przy **następnej wiadomości** klienta (bez pushu w tle); 🔔 nie trafia do sesji
SDK, więc po F5 znika z widoku czatu. Panel "Moje zgłoszenia" odświeża statusy co 5 s niezależnie od tego.

## Zdarzenia (audyt)

`claim_events(claim_id, from_status, to_status, actor, note, created_at)`; `actor`:

| Wartość | Znaczenie |
|---|---|
| `user:<id>` | klient złożył zgłoszenie |
| `system:auto_review` | start review, błędy review |
| `system:rules` | auto-akceptacja regułami |
| `agent:reviewer` | rekomendacja LLM, przejście do bramki |
| `staff:<id>` | przejęcie, decyzja pracownika |

Historia jest dostępna w `GET /api/claims/{id}`, w narzędziach `get_claim` / `get_claim_status` i w panelu pracownika.
