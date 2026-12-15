#!/usr/bin/env python3
"""Minimalne evals retrievalu: hit@k i MRR dla kilku konfiguracji (vector / fts / hybrid / +mmr / +flashrank).

Złoty zestaw: evals.json (pytanie -> oczekiwane pliki źródłowe, opcjonalnie fragment nazwy sekcji "section" i filtr SQL "where").
Bez LLM-as-judge: tanio (1 embedding na pytanie, cache w pamięci) i deterministycznie.

  python labs/06-rag/evals.py            # tabela metryk dla wszystkich konfiguracji
  python labs/06-rag/evals.py -v         # + lista pytań, na których dana konfiguracja zawiodła
  python labs/06-rag/evals.py --min-hit 0.8   # kod wyjścia 1, gdy hit@k hybrydy < 0.8 (np. do CI)
"""

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from rag_common import connect, get_embeddings, search

load_dotenv()

CONFIGS = [  # (nazwa, mode, rerank)
    ("vector", "vector", "none"),
    ("fts (BM25)", "fts", "none"),
    ("hybrid (RRF)", "hybrid", "none"),
    ("hybrid + mmr", "hybrid", "mmr"),
    ("hybrid + flashrank", "hybrid", "flashrank"),
]

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("-k", type=int, default=3, help="hit@k i MRR liczone na top-k")
parser.add_argument("-v", "--verbose", action="store_true", help="pokaż pytania, które nie trafiły")
parser.add_argument("--min-hit", type=float, help="próg hit@k dla konfiguracji 'hybrid (RRF)'")
parser.add_argument("--skip-flashrank", action="store_true", help="pomiń reranker (bez pobierania modelu)")
args = parser.parse_args()

cases = json.loads((Path(__file__).parent / "evals.json").read_text(encoding="utf-8"))
conn, embeddings = connect(), get_embeddings()

print(f"{len(cases)} pytań, k={args.k}\n")
print(f"{'konfiguracja':<22} {'hit@' + str(args.k):>7} {'MRR':>6}")
results = {}
for name, mode, rerank in CONFIGS:
    if args.skip_flashrank and rerank == "flashrank":
        continue
    hits, rr, misses = 0, 0.0, []
    for case in cases:
        docs = search(conn, case["q"], k=args.k, mode=mode, rerank=rerank,
                      where=case.get("where"), embeddings=embeddings)
        sources = [d.metadata["source"] for d in docs]
        # trafienie = oczekiwany plik (+ opcjonalnie fragment nazwy sekcji, gdy test ma być na poziomie chunka)
        rank = next((i for i, d in enumerate(docs, 1)
                     if d.metadata["source"] in case["expected"]
                     and case.get("section", "").lower() in (d.metadata.get("section") or "").lower()), None)
        if rank:
            hits += 1
            rr += 1 / rank
        else:
            misses.append((case["q"], sources))
    results[name] = hits / len(cases)
    print(f"{name:<22} {hits / len(cases):>7.2f} {rr / len(cases):>6.2f}")
    if args.verbose:
        for q, got in misses:
            print(f"    ✗ {q}  -> {got}")

if args.min_hit is not None and results["hybrid (RRF)"] < args.min_hit:
    print(f"\nFAIL: hit@{args.k} hybrydy {results['hybrid (RRF)']:.2f} < {args.min_hit}")
    sys.exit(1)
