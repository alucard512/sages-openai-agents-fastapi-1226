#!/usr/bin/env python3
"""Query: embedding pytania -> wyszukiwanie (wektor / FTS5 / hybryda RRF) z filtrami SQL -> ranking.

Przykłady:
  python labs/06-rag/query.py "Ile kosztuje dostawa paczkomatem?"
  python labs/06-rag/query.py "termin zwrotu" --mode vector --min-year 2025
  python labs/06-rag/query.py "gwarancja" --category faq --rerank flashrank
  python labs/06-rag/query.py "jak zwrócić towar" --where "doc_type = 'md' AND year >= 2024" --rerank mmr
  python labs/06-rag/query.py "ile mam czasu na zwrot?" --answer   # dodatkowo odpowiedź LLM na bazie kontekstu
"""

import argparse
import json
import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from rag_common import build_where, connect, get_embeddings, search

load_dotenv()

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("question")
parser.add_argument("-k", type=int, default=4, help="ile wyników zwrócić")
parser.add_argument("--mode", choices=["vector", "fts", "hybrid"], default="hybrid")
parser.add_argument("--rerank", choices=["none", "mmr", "flashrank"], default="none")
parser.add_argument("--category", help="filtr meta: kategoria (regulamin, zwroty, faq, magazyn, cennik)")
parser.add_argument("--min-year", type=int, help="filtr meta: rok dokumentu >= wartość")
parser.add_argument("--doc-type", choices=["md", "pdf"], help="filtr meta: typ pliku")
parser.add_argument("--where", help="dowolny filtr SQL na widoku chunks_meta (source, doc_type, category, year, page, section)")
parser.add_argument("--answer", action="store_true", help="wygeneruj odpowiedź LLM na podstawie znalezionych chunków")
args = parser.parse_args()

conn = connect()
where = build_where(args.category, args.min_year, args.doc_type, args.where)
print(f"Zapytanie: {args.question!r} | mode={args.mode} rerank={args.rerank} k={args.k} where={where or '-'}\n")

docs = search(conn, args.question, k=args.k, mode=args.mode, rerank=args.rerank, where=where, embeddings=get_embeddings())
if not docs:
    print("Brak wyników (sprawdź filtry albo uruchom najpierw ingest.py).")

for i, d in enumerate(docs, start=1):
    m = d.metadata
    scores = {key: m[key] for key in ("rrf_score", "relevance_score") if key in m}
    where_from = f"{m['source']}" + (f" s.{m['page'] + 1}" if m.get("page") is not None else "")
    print(f"{i}. [{where_from}] kategoria={m.get('category')} rok={m.get('year')} {scores}")
    print("   " + d.page_content.replace("\n", "\n   ") + "\n")

if args.answer and docs:
    llm = ChatOpenAI(model=os.environ["OPENAI_MODEL"], temperature=0)
    context = "\n\n".join(f"[{d.metadata['source']}]\n{d.page_content}" for d in docs)
    messages = [
        ("system", "Odpowiadasz po polsku wyłącznie na podstawie kontekstu. Jeśli brak odpowiedzi w kontekście, "
                   "powiedz, że nie wiesz. Na końcu podaj źródła w nawiasach kwadratowych."),
        ("human", f"Kontekst:\n{context}\n\nPytanie: {args.question}"),
    ]
    answer = llm.invoke(messages)
    print("--- Odpowiedź ---")
    print(answer.content)

    # Odkomentuj, aby zobaczyć logi całej rozmowy (wejście, odpowiedzi):
    # print("\n--- Elementy rozmowy ---")
    # history = [{"role": r, "content": c} for r, c in messages] + [{"role": "assistant", "content": answer.content}]
    # print(json.dumps(history, indent=2, ensure_ascii=False))
