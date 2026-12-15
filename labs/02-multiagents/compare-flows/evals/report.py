#!/usr/bin/env python3

import json
import time
from collections import defaultdict
from pathlib import Path

RESULTS_DIR = Path(__file__).parent / "results"


def _avg(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _pct(num: int, den: int) -> str:
    return f"{100 * num / den:.0f}%" if den else "-"


def print_table(headers: list[str], rows: list[list[str]]) -> None:
    widths = [max(len(str(r[i])) for r in [headers] + rows) for i in range(len(headers))]
    line = lambda cells: " | ".join(str(c).ljust(w) for c, w in zip(cells, widths))
    print(line(headers))
    print("-+-".join("-" * w for w in widths))
    for row in rows:
        print(line(row))


def summary(records: list[dict], configs: list[str], concurrency: int) -> None:
    by_config = defaultdict(list)
    for r in records:
        by_config[r["config"]].append(r)

    print(f"\n=== Podsumowanie per konfiguracja (concurrency={concurrency}) ===")
    rows = []
    for name in configs:
        rs = by_config.get(name, [])
        ok = [r for r in rs if not r["error"]]
        rows.append([
            name,
            _pct(sum(r["passed"] for r in ok), len(ok)),
            _pct(sum(r["checks"].get("path", False) for r in ok), len(ok)),
            _pct(sum(r["checks"].get("tools", False) for r in ok), len(ok)),
            _pct(sum(r["checks"].get("text", False) for r in ok), len(ok)),
            f"{_avg([r['elapsed_s'] for r in ok]):.1f}s" + ("*" if concurrency > 1 else ""),
            f"{_avg([r['input_tokens'] for r in ok]):.0f}/{_avg([r['output_tokens'] for r in ok]):.0f}",
            f"{_avg([r['requests'] for r in ok]):.1f}",
            str(sum(r["rate_limited"] for r in rs)),
            str(len(rs) - len(ok)),
        ])
    print_table(
        ["konfiguracja", "pass", "ścieżka", "narzędzia", "tekst", "śr. czas", "śr. tokeny in/out",
         "śr. żądań", "429", "błędy"],
        rows,
    )
    if concurrency > 1:
        print("* czas orientacyjny przy concurrency > 1 (konkurencja o limity i ponowienia)")

    print("\n=== Pass-rate: przypadek x konfiguracja (zaliczone/przebiegi) ===")
    case_ids = list(dict.fromkeys(r["case"] for r in records))
    short = {name: f"c{i + 1}" for i, name in enumerate(configs)}
    rows = []
    for case in case_ids:
        row = [case]
        for name in configs:
            rs = [r for r in by_config.get(name, []) if r["case"] == case and not r["error"]]
            row.append(f"{sum(r['passed'] for r in rs)}/{len(rs)}" if rs else "-")
        rows.append(row)
    print_table(["przypadek"] + [short[n] for n in configs], rows)
    print("Legenda: " + ", ".join(f"{short[n]}={n}" for n in configs))


def save_json(records: list[dict], meta: dict) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"evals-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps({"meta": meta, "records": records}, indent=2, ensure_ascii=False),
                    encoding="utf-8")
    return path
