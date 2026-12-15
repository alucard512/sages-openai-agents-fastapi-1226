# Szablon: kontynuacja tego samego zadania

Nacisk: dokładny stan pracy, następny krok i sposób weryfikacji. Agent ma wznowić
dokładnie w miejscu, w którym skończono.

```markdown
# Handoff (kontynuacja): <temat> (<data>)

## Cel
<pierwotny cel zadania i intencja użytkownika: po co to jest>

## Zachować bezwzględnie
<część po `--` przepisana DOSŁOWNIE, bez streszczania; do tego rzeczy uznane przez
agenta za krytyczne, oznaczone "(od agenta)">

## Stan
- Zrobione i zweryfikowane: ... (co uruchomiono / sprawdzono)
- Zrobione, niezweryfikowane: ...
- W toku (niedokończone, w jakim miejscu przerwano): ...
- Zostało: ...

## Następny krok
<jedna konkretna pierwsza czynność, od której agent ma zacząć>

## Decyzje i odrzucone opcje
- <decyzja> — dlaczego; odrzucone: <opcja> — dlaczego

## Kluczowe pliki i źródła
- `ścieżka` — rola; co w sesji zmieniono (lista z `git status` / `git diff --stat`)

## Pułapki i rzeczy nieoczywiste
- błędy, które wystąpiły, ich przyczyny i obejścia
- rzeczy tymczasowe lub celowo "dziwne"
- założenia niezweryfikowane

## Jak uruchomić i zweryfikować
- komendy oraz kryterium ukończenia ("gotowe, gdy ...")

## Otwarte pytania
- kwestie wymagające decyzji użytkownika
```
