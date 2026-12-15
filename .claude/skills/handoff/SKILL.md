---
name: handoff
description: Tworzy handoff (notatkę przekazania) dla kolejnego agenta, który startuje "na zimno", bez dostępu do tej rozmowy. Użyj tylko, gdy użytkownik wpisze /handoff.
argument-hint: "[nowe zadanie] -- [co zachować]"
disable-model-invocation: true
---

# Handoff dla kolejnego agenta

Napisz dokument, na podstawie którego nowy agent kontynuuje tę pracę albo zaczyna nowe
zadanie, mając dostęp tylko do tego dokumentu i do źródeł (repo, dokumentacja), a nie do
tej rozmowy. Każde zdanie ma zmieniać to, co agent zrobi. Pomiń to, co odczyta z repo
sam (struktura katalogów, oczywiste importy). Zasady z `CLAUDE.md` i `AGENTS.md` ładują
się agentowi automatycznie, więc ich nie powtarzaj.

## Argumenty

Surowe argumenty: `$ARGUMENTS`

Format: `[nowe zadanie] -- [co zachować]`. Podziel po pierwszym ` -- `.

- **Nowe zadanie** (część przed `--`): cel następnego agenta.
- **Co zachować** (część po `--`): rzeczy, które mają przetrwać w całości (decyzje,
  fragmenty, ścieżki, ograniczenia). Puste = sam wybierz, co jest krytyczne.
- Brak separatora: cały tekst traktuj jako *nowe zadanie*.

## Wybór szablonu

Szablony leżą obok tego pliku. Wczytaj (Read) dokładnie jeden:

| Tryb | Kiedy | Szablon |
|---|---|---|
| Kontynuacja | część "nowe zadanie" jest pusta | `.claude/skills/handoff/szablon-kontynuacja.md` |
| Nowe zadanie | część "nowe zadanie" jest niepusta | `.claude/skills/handoff/szablon-nowe-zadanie.md` |

Szablon podaje strukturę i to, na czym położyć nacisk. Nie mieszaj obu.

## Kroki

1. **Wybierz tryb** i wczytaj odpowiedni szablon.
2. **Zweryfikuj stan, nie polegaj na pamięci**: `git status`, `git log -n 10 --oneline`,
   `git diff --stat`. Lista zmienionych i nowych plików ma pochodzić z gita.
3. **Oddziel fakty od hipotez**: co uruchomiono i sprawdzono, a co tylko napisano lub
   założono.
4. **Wypełnij szablon**. Sekcję *Zachować bezwzględnie* wypełnij dosłownie z drugiego
   argumentu.
5. **Zapisz** do `docs/handoffs/YYYY-MM-DD_HH-MM-<slug>.md` (slug: 2–5 słów, kebab-case).
   Jeśli w repo istnieje już katalog z handoffami (sprawdź Glob-em w `docs/`, pomijając
   `docs/ai-sessions/`), użyj go zamiast `docs/handoffs/`.
6. **Autokontrola** przed odpowiedzią:
   - czy agent bez rozmowy może zacząć bez pytań, na które odpowiedź już padła,
   - brak sekretów i wartości z `.env`,
   - brak odniesień typu "jak ustaliliśmy", "ten plik" (zawsze nazwa i ścieżka).
7. **Odpowiedz użytkownikowi**: ścieżka pliku i krótki prompt startowy do wklejenia
   nowemu agentowi (2–4 zdania: przeczytaj plik, cel, pierwszy krok). Nie wklejaj całego
   handoffu do odpowiedzi.

Nie commituj ani nie uruchamiaj kodu labów w ramach tego skilla, chyba że użytkownik o to
poprosi.

## Forma

Cały dokument po polsku, skanowalny (nagłówki, listy), najważniejsze u góry, zwykle
1–2 ekrany. Konkrety zamiast ogólników: ścieżki, nazwy funkcji, komendy.
