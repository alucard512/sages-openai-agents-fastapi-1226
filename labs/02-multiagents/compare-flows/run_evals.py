#!/usr/bin/env python3

import argparse
import asyncio
import json
import time

from dotenv import load_dotenv

load_dotenv()

from evals import report  # noqa: E402
from evals.cases import CASES  # noqa: E402
from evals.checks import evaluate  # noqa: E402
from evals.ratelimit import GLOBAL_429, RunStats, current_stats, install_429_logging  # noqa: E402
from flows import agent_as_tool, code_router, handoffs, hybrid  # noqa: E402
from shop_agents.context import make_context  # noqa: E402

# Konfiguracje do porównania: (nazwa, funkcja run workflow, argumenty wariantu).
# Edytuj tę listę, żeby dodać / usunąć warianty - bez fabryk i dodatkowej konfiguracji.
CONFIGS = [
    ("handoffs", handoffs.run, {}),
    ("handoffs+nest", handoffs.run, {"nest_history": True}),
    ("handoffs+back", handoffs.run, {"back_to_triage": True}),
    ("handoffs+back+nest", handoffs.run, {"back_to_triage": True, "nest_history": True}),
    ("as_tool", agent_as_tool.run, {}),
    ("as_tool+parallel", agent_as_tool.run, {"parallel_tool_calls": True}),
    ("hybrid", hybrid.run, {}),
    ("hybrid+nest", hybrid.run, {"nest_history": True}),
    ("router seq+llm", code_router.run, {}),
    ("router seq+concat", code_router.run, {"compose": "concat"}),
    ("router par+llm", code_router.run, {"parallel": True}),
    ("router par+concat", code_router.run, {"parallel": True, "compose": "concat"}),
]


async def run_one(config, case, repeat: int, semaphore: asyncio.Semaphore) -> dict:
    name, run, options = config
    record = {
        "config": name, "case": case.id, "category": case.category, "repeat": repeat,
        "passed": False, "checks": {}, "error": None, "path": [], "tool_calls": [],
        "final_output": "", "visible_text": "", "input_tokens": 0, "output_tokens": 0, "requests": 0,
        "elapsed_s": 0.0, "rate_limited": 0, "rate_limit_events": [],
    }
    async with semaphore:
        stats = RunStats()
        current_stats.set(stats)  # hook 429 zlicza do tego przebiegu (ContextVar dziedziczą zadania potomne)
        ctx = make_context(case.user_id)  # świeże serwisy - refund mutuje stan
        try:
            flow = await run(case.turns, ctx, **options)
            checks = evaluate(case, flow, ctx)
            record.update(
                checks=checks, passed=all(checks.values()), path=flow.path,
                tool_calls=flow.tool_calls, final_output=flow.final_output, visible_text=flow.visible_text,
                input_tokens=flow.usage.input_tokens, output_tokens=flow.usage.output_tokens,
                requests=flow.usage.requests, elapsed_s=round(flow.elapsed_s, 2),
            )
        except Exception as exc:  # błąd przebiegu (np. 429 po ponowieniach) != niezaliczony
            record["error"] = f"{type(exc).__name__}: {exc}"[:300]
        record["rate_limited"] = stats.rate_limited
        record["rate_limit_events"] = stats.events
    mark = "ERR" if record["error"] else ("ok " if record["passed"] else "FAIL")
    print(f"[{mark}] {name:20s} {case.id:24s} #{repeat + 1}  path={'>'.join(record['path'])}", flush=True)
    return record


async def main() -> None:
    parser = argparse.ArgumentParser(description="Evale porównujące workflow multi-agentowe.")
    parser.add_argument("--flow", help="filtr konfiguracji (podciąg nazwy, np. 'router')")
    parser.add_argument("--case", help="filtr przypadków (podciąg id lub kategorii)")
    parser.add_argument("--repeats", type=int, default=3, help="powtórzeń każdego przypadku (pass-rate)")
    parser.add_argument("--concurrency", type=int, default=64, help="maks. równoległych przebiegów")
    parser.add_argument("--list", action="store_true", help="pokaż konfiguracje i przypadki")
    args = parser.parse_args()

    configs = [c for c in CONFIGS if not args.flow or args.flow in c[0]]
    cases = [c for c in CASES if not args.case or args.case in c.id or args.case in c.category]
    if args.list:
        print("Konfiguracje:", *[c[0] for c in configs], sep="\n  ")
        print("Przypadki:", *[f"{c.id} ({c.category})" for c in cases], sep="\n  ")
        return

    install_429_logging()
    semaphore = asyncio.Semaphore(args.concurrency)
    total = len(configs) * len(cases) * args.repeats
    print(f"Przebiegi: {total} ({len(configs)} konfiguracji x {len(cases)} przypadków x "
          f"{args.repeats}), concurrency={args.concurrency}\n", flush=True)

    started = time.perf_counter()
    records = await asyncio.gather(*[
        run_one(config, case, repeat, semaphore)
        for config in configs for case in cases for repeat in range(args.repeats)
    ])
    wall = time.perf_counter() - started

    report.summary(records, [c[0] for c in configs], args.concurrency)
    print(f"\nŁączny czas: {wall:.0f}s, odpowiedzi 429 (każda próba): {len(GLOBAL_429)}")
    meta = {"repeats": args.repeats, "concurrency": args.concurrency, "wall_s": round(wall, 1),
            "rate_limited_total": len(GLOBAL_429), "flow_filter": args.flow, "case_filter": args.case}
    print(f"Wyniki zapisano: {report.save_json(records, meta)}")

    # Odkomentuj, aby zobaczyć logi wszystkich przebiegów (ścieżka, narzędzia, odpowiedź końcowa):
    # print("\n--- Elementy rozmowy ---")
    # print(json.dumps(records, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
