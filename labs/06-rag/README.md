# Lab 06 - RAG: LangChain + SQLite (sqlite-vec + FTS5)

Dwa niezależne skrypty (+ evals) nad jedną bazą `data/rag.db`:

| Skrypt | Co robi |
|---|---|
| `ingest.py` | loading (md + pdf) -> splitting -> embeddingi `text-embedding-3-small` -> SQLite |
| `query.py` | embedding pytania -> wyszukiwanie + filtry SQL -> ranking (-> opcjonalnie odpowiedź LLM) |
| `evals.py` | hit@k i MRR dla konfiguracji vector / fts / hybrid / +mmr / +flashrank |
| `rag_common.py` | połączenie z SQLite, `HybridRetriever` (LangChain `BaseRetriever`), RRF, MMR, reranker |
| `make_sample_pdfs.py` | jednorazowy generator przykładowych PDF-ów (już wygenerowane w `data/docs`) |

## Gotowe elementy (nie piszemy ich sami)

- **sqlite-vec** + `SQLiteVec` z `langchain-community` - tabela wektorów `chunks_vec` (vec0, KNN)
- **FTS5** (wbudowane w SQLite) - BM25 jako drugi ranking, tokenizer `unicode61 remove_diacritics`
- `DirectoryLoader` + `TextLoader` (md, front matter YAML -> metadane) i `PyPDFLoader` (pdf, strona = Document)
- `MarkdownHeaderTextSplitter` + `RecursiveCharacterTextSplitter`
- `OpenAIEmbeddings` (`langchain-openai`)
- `maximal_marginal_relevance` (`langchain-core`) i `FlashrankRerank` (lokalny cross-encoder ONNX)

## Użycie

```bash
python labs/06-rag/ingest.py --dry-run     # sam loading + splitting, bez kosztów
python labs/06-rag/ingest.py               # buduje data/rag.db
python labs/06-rag/query.py "Ile kosztuje dostawa paczkomatem?"
python labs/06-rag/query.py "termin zwrotu" --mode vector --min-year 2025
python labs/06-rag/query.py "gwarancja" --category faq --rerank flashrank
python labs/06-rag/query.py "jak zwrócić towar" --where "doc_type = 'md' AND year >= 2024" --rerank mmr
python labs/06-rag/query.py "ile mam czasu na zwrot?" --answer
python labs/06-rag/evals.py -v             # --skip-flashrank pomija pobieranie modelu rerankera
```

## Jak to działa

1. Metadane chunka (`source`, `doc_type`, `category`, `year`, `page`, `section`) są JSON-em w kolumnie `metadata`;
   widok `chunks_meta` wyciąga je do kolumn (`json_extract`), dzięki czemu filtr to zwykły SQL (`--where`).
2. Filtr jest stosowany **przed** KNN (`rowid IN (SELECT ...)` w zapytaniu vec0) i przed BM25 -
   dostajemy zawsze pełne k wyników z dozwolonego podzbioru.
3. `hybrid` łączy rankingi wektorowy i BM25 przez Reciprocal Rank Fusion (`1/(60+pozycja)`).
4. `--rerank mmr` zróżnicowuje wyniki, `--rerank flashrank` przelicza kandydatów cross-encoderem
   (`ms-marco-MultiBERT-L-12`, pobierany do `data/flashrank/` przy pierwszym użyciu).
5. Evals trafiają na poziomie pliku (opcjonalnie sekcji) - patrz `evals.json`.

Uwaga: dystans sqlite-vec to domyślnie L2; embeddingi OpenAI są znormalizowane, więc kolejność jest taka sama jak dla cosinusa.
BM25 w FTS5 nie ma stemmingu dla polskiego (stąd słabsze wyniki `fts` na parafrazach - to dobry temat do dyskusji).
