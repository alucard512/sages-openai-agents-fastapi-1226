#!/usr/bin/env python3

import copy

from services.fixtures import FAQ


def _matches(word: str, keyword: str) -> bool:
    """Prosty 'stemming': słowa pasują, jeśli mają wspólny początek (min. 5 znaków)."""
    n = min(5, len(word), len(keyword))
    return n >= 3 and word[:n] == keyword[:n]


class FaqService:
    """Wyszukiwarka zasad zamówień i zwrotów - dopasowanie słów kluczowych (jak w lab 02)."""

    def __init__(self, rules: list[dict] | None = None) -> None:
        self._rules = copy.deepcopy(FAQ) if rules is None else rules

    def all(self) -> list[dict]:
        """Wszystkie zasady (resource MCP shop://rules)."""
        return copy.deepcopy(self._rules)

    def search(self, query: str, limit: int = 3) -> list[dict]:
        words = [w.strip(".,?!;:()\"'").lower() for w in query.split()]
        words = [w for w in words if len(w) >= 3]
        scored = []
        for rule in self._rules:
            score = sum(
                1 for kw in rule["keywords"] if any(_matches(w, kw.lower()) for w in words)
            )
            if score:
                scored.append((score, rule))
        scored.sort(key=lambda pair: -pair[0])
        return [{"topic": r["topic"], "text": r["text"]} for _, r in scored[:limit]]
