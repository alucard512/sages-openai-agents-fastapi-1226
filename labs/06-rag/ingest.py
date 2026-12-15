#!/usr/bin/env python3
"""Ingestion: wczytanie md/pdf -> splitting -> embeddingi (OpenAI) -> SQLite + sqlite-vec + FTS5.

Użycie:
  python labs/06-rag/ingest.py             # przebudowuje bazę (data/rag.db)
  python labs/06-rag/ingest.py --dry-run   # tylko loading + splitting, bez embeddingów (0 kosztów)
"""

import argparse
import re
from collections import Counter

import yaml
from dotenv import load_dotenv
from langchain_community.document_loaders import DirectoryLoader, PyPDFLoader, TextLoader
from langchain_community.vectorstores import SQLiteVec
from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from rag_common import DB_PATH, DOCS_DIR, EMBEDDING_MODEL, TABLE, connect, ensure_sql_objects, get_embeddings

load_dotenv()

# Metadane PDF-ów (md mają front matter YAML); brakujące wartości: kategoria "inne", rok z nazwy pliku
PDF_META = {
    "instrukcja-magazyn.pdf": {"category": "magazyn", "year": 2025},
    "cennik-dostaw-2025.pdf": {"category": "cennik", "year": 2025},
}

FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
CHUNK_SIZE, CHUNK_OVERLAP = 500, 80


def load_markdown() -> list[Document]:
    loader = DirectoryLoader(
        str(DOCS_DIR), glob="**/*.md", loader_cls=TextLoader, loader_kwargs={"encoding": "utf-8"}
    )
    docs = []
    for doc in loader.load():
        text = doc.page_content
        meta = {}
        if m := FRONT_MATTER.match(text):
            meta = yaml.safe_load(m.group(1)) or {}
            text = text[m.end():]
        docs.append(Document(page_content=text, metadata={**doc.metadata, **meta, "doc_type": "md"}))
    return docs


def load_pdf() -> list[Document]:
    loader = DirectoryLoader(str(DOCS_DIR), glob="**/*.pdf", loader_cls=PyPDFLoader)
    docs = []
    for doc in loader.load():  # PyPDFLoader: jeden Document na stronę
        name = doc.metadata["source"].replace("\\", "/").split("/")[-1]
        year = re.search(r"(20\d\d)", name)
        meta = {"category": "inne", "year": int(year.group(1)) if year else None, **PDF_META.get(name, {})}
        docs.append(Document(page_content=doc.page_content, metadata={**doc.metadata, **meta, "doc_type": "pdf"}))
    return docs


def split(docs: list[Document]) -> list[Document]:
    """Markdown: najpierw po nagłówkach (# / ##), potem rekurencyjnie po rozmiarze. PDF: tylko po rozmiarze."""
    by_headers = MarkdownHeaderTextSplitter([("#", "h1"), ("##", "h2")])
    by_size = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks = []
    for doc in docs:
        base = {**doc.metadata, "source": doc.metadata["source"].replace("\\", "/").split("/")[-1]}
        if doc.metadata["doc_type"] == "md":
            for part in by_headers.split_text(doc.page_content):
                section = " / ".join(filter(None, [part.metadata.get("h1"), part.metadata.get("h2")]))
                for piece in by_size.split_text(part.page_content):
                    # nagłówek sekcji dopisany do treści: lepszy embedding i lepszy BM25
                    chunks.append(Document(f"{section}\n{piece}", metadata={**base, "section": section}))
        else:
            for piece in by_size.split_text(doc.page_content):
                chunks.append(Document(piece, metadata={**base, "section": None, "page": doc.metadata.get("page")}))
    return chunks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="tylko loading + splitting, bez embeddingów")
    args = parser.parse_args()

    docs = load_markdown() + load_pdf()
    chunks = split(docs)
    per_file = Counter(c.metadata["source"] for c in chunks)
    print(f"Załadowano {len(docs)} dokumentów/stron -> {len(chunks)} chunków (size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP})")
    for name, n in sorted(per_file.items()):
        print(f"  {name}: {n}")

    if args.dry_run:
        for c in chunks[:3]:
            print("---", c.metadata)
            print(c.page_content)
        return

    # pełna przebudowa indeksu (prosto i idempotentnie)
    conn = connect()
    for obj in (f"{TABLE}_embed_text",):
        conn.execute(f"DROP TRIGGER IF EXISTS {obj}")
    conn.execute(f"DROP TABLE IF EXISTS {TABLE}_vec")
    conn.execute(f"DROP TABLE IF EXISTS {TABLE}")
    conn.commit()

    store = SQLiteVec(table=TABLE, connection=conn, embedding=get_embeddings())
    ids = store.add_documents(chunks)  # embeddingi OpenAI + zapis do chunks / chunks_vec
    ensure_sql_objects(conn)  # widok chunks_meta (filtry SQL) + indeks FTS5
    print(f"Zindeksowano {len(ids)} chunków modelem {EMBEDDING_MODEL} -> {DB_PATH}")


if __name__ == "__main__":
    main()
