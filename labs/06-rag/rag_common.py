#!/usr/bin/env python3
"""Wspólne elementy labu RAG: połączenie z SQLite (+sqlite-vec), embeddingi i retriever hybrydowy."""

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Optional

import numpy as np
from dotenv import load_dotenv
from langchain_community.vectorstores import SQLiteVec
from langchain_community.vectorstores.sqlitevec import serialize_f32
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_core.vectorstores.utils import maximal_marginal_relevance
from langchain_openai import OpenAIEmbeddings

load_dotenv()

LAB_DIR = Path(__file__).parent
DB_PATH = Path(os.environ.get("RAG_DB_PATH", LAB_DIR / "data" / "rag.db"))
DOCS_DIR = Path(os.environ.get("RAG_DOCS_DIR", LAB_DIR / "data" / "docs"))
EMBEDDING_MODEL = os.environ.get("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")

# tabela tworzona przez SQLiteVec: (rowid, text, metadata, text_embedding) + wirtualna chunks_vec (vec0)
TABLE = "chunks"

_QUERY_CACHE: dict[str, list[float]] = {}  # embeddingi zapytań (evals pyta o to samo wiele razy)


def get_embeddings() -> OpenAIEmbeddings:
    return OpenAIEmbeddings(model=EMBEDDING_MODEL)


def connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Połączenie z załadowanym rozszerzeniem sqlite-vec (robi to SQLiteVec.create_connection)."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return SQLiteVec.create_connection(str(db_path))


def ensure_sql_objects(conn: sqlite3.Connection) -> None:
    """Widok z metadanymi jako kolumnami (pod filtry SQL) + indeks pełnotekstowy FTS5."""
    conn.executescript(
        f"""
        DROP VIEW IF EXISTS chunks_meta;
        CREATE VIEW chunks_meta AS
        SELECT rowid,
               json_extract(metadata, '$.source')   AS source,
               json_extract(metadata, '$.doc_type') AS doc_type,
               json_extract(metadata, '$.category') AS category,
               json_extract(metadata, '$.year')     AS year,
               json_extract(metadata, '$.page')     AS page,
               json_extract(metadata, '$.section')  AS section
        FROM {TABLE};

        -- FTS5 (wbudowane w SQLite): indeks zewnętrzny nad kolumną text tabeli chunks
        DROP TABLE IF EXISTS chunks_fts;
        CREATE VIRTUAL TABLE chunks_fts USING fts5(
            text, content='{TABLE}', content_rowid='rowid',
            tokenize='unicode61 remove_diacritics 2'
        );
        INSERT INTO chunks_fts(chunks_fts) VALUES ('rebuild');
        """
    )
    conn.commit()


def fts_query(text: str) -> str:
    """Zamienia pytanie na bezpieczne zapytanie FTS5: tokeny w cudzysłowach, połączone OR."""
    tokens = [t for t in re.findall(r"\w+", text.lower()) if len(t) > 2]
    return " OR ".join(f'"{t}"' for t in tokens)


class HybridRetriever(BaseRetriever):
    """Retriever: wektor (sqlite-vec) i/lub BM25 (FTS5) + filtry SQL + opcjonalne MMR.

    mode:   "vector" | "fts" | "hybrid" (RRF z obu rankingów)
    where:  fragment SQL na kolumnach widoku chunks_meta, np. "category = 'faq' AND year >= 2025"
    mmr:    zróżnicowanie wyników (Maximal Marginal Relevance) na liście kandydatów
    """

    conn: Any
    embeddings: Any
    k: int = 4
    mode: str = "hybrid"
    where: Optional[str] = None
    mmr: bool = False
    candidates: int = 20  # tyle kandydatów z każdego rankingu trafia do fuzji (RRF)
    rrf_k: int = 60

    def _embed(self, query: str) -> list[float]:
        if query not in _QUERY_CACHE:
            _QUERY_CACHE[query] = self.embeddings.embed_query(query)
        return _QUERY_CACHE[query]

    def _filter_sql(self) -> str:
        return f"AND rowid IN (SELECT rowid FROM chunks_meta WHERE {self.where})" if self.where else ""

    def _vector_ids(self, qvec: list[float]) -> list[tuple[int, float]]:
        # filtr po rowid jest stosowany PRZED KNN (pre-filtering), więc dostajemy zawsze k wyników
        rows = self.conn.execute(
            f"""SELECT rowid, distance FROM {TABLE}_vec
                WHERE text_embedding MATCH ? AND k = ? {self._filter_sql()}
                ORDER BY distance""",
            (serialize_f32(qvec), self.candidates),
        ).fetchall()
        return [(r["rowid"], r["distance"]) for r in rows]

    def _fts_ids(self, query: str) -> list[tuple[int, float]]:
        q = fts_query(query)
        if not q:
            return []
        filt = f"AND chunks_fts.rowid IN (SELECT rowid FROM chunks_meta WHERE {self.where})" if self.where else ""
        rows = self.conn.execute(
            f"""SELECT rowid, bm25(chunks_fts) AS score FROM chunks_fts
                WHERE chunks_fts MATCH ? {filt}
                ORDER BY score LIMIT ?""",  # bm25() w FTS5: im mniejsze (bardziej ujemne), tym lepiej
            (q, self.candidates),
        ).fetchall()
        return [(r["rowid"], r["score"]) for r in rows]

    def _load(self, ids: list[int]) -> dict[int, sqlite3.Row]:
        marks = ",".join("?" * len(ids))
        rows = self.conn.execute(
            f"SELECT rowid, text, metadata, text_embedding FROM {TABLE} WHERE rowid IN ({marks})", ids
        ).fetchall()
        return {r["rowid"]: r for r in rows}

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun | None = None
    ) -> list[Document]:
        qvec = self._embed(query) if self.mode in ("vector", "hybrid") else None
        vec = self._vector_ids(qvec) if qvec is not None else []
        fts = self._fts_ids(query) if self.mode in ("fts", "hybrid") else []

        # Reciprocal Rank Fusion: score = suma 1/(rrf_k + pozycja) z każdego rankingu
        scores: dict[int, float] = {}
        for ranking in (vec, fts):
            for pos, (rid, _) in enumerate(ranking, start=1):
                scores[rid] = scores.get(rid, 0.0) + 1.0 / (self.rrf_k + pos)
        ranked = sorted(scores, key=scores.get, reverse=True)
        if not ranked:
            return []

        rows = self._load(ranked)
        if self.mmr and qvec is not None:
            pool = ranked[: self.candidates]
            embs = [np.frombuffer(rows[i]["text_embedding"], dtype=np.float32).tolist() for i in pool]
            picked = maximal_marginal_relevance(np.array(qvec), embs, lambda_mult=0.6, k=self.k)
            ranked = [pool[i] for i in picked]
        else:
            ranked = ranked[: self.k]

        docs = []
        for rid in ranked:
            meta = json.loads(rows[rid]["metadata"]) or {}
            meta.update(chunk_id=rid, rrf_score=round(scores[rid], 5))
            docs.append(Document(page_content=rows[rid]["text"], metadata=meta))
        return docs


def build_retriever(conn, embeddings=None, **kwargs) -> HybridRetriever:
    return HybridRetriever(conn=conn, embeddings=embeddings or get_embeddings(), **kwargs)


def build_where(category: str | None = None, min_year: int | None = None,
                doc_type: str | None = None, where: str | None = None) -> str | None:
    """Składa filtr SQL na widoku chunks_meta z prostych flag + dowolnego fragmentu --where."""
    parts = []
    if category:
        parts.append("category = '%s'" % category.replace("'", "''"))
    if min_year:
        parts.append(f"year >= {int(min_year)}")
    if doc_type:
        parts.append("doc_type = '%s'" % doc_type.replace("'", "''"))
    if where:
        parts.append(f"({where})")
    return " AND ".join(parts) or None


_RANKER = None


def flashrank_reranker(top_n: int):
    """Reranker cross-encoder (FlashRank, lokalny ONNX; model wielojęzyczny pobierany przy 1. użyciu)."""
    global _RANKER
    from flashrank import Ranker
    from langchain_community.document_compressors import FlashrankRerank

    if _RANKER is None:
        _RANKER = Ranker(model_name="ms-marco-MultiBERT-L-12", cache_dir=str(LAB_DIR / "data" / "flashrank"))
    return FlashrankRerank(client=_RANKER, top_n=top_n)


def search(conn, query: str, k: int = 4, mode: str = "hybrid", rerank: str = "none",
           where: str | None = None, embeddings=None) -> list[Document]:
    """Cały pipeline: kandydaci (vector/fts/hybrid + filtr SQL) -> opcjonalnie MMR lub FlashRank -> top k.

    rerank: "none" | "mmr" | "flashrank"
    """
    retriever = build_retriever(
        conn, embeddings, mode=mode, where=where, mmr=(rerank == "mmr"),
        k=max(k, 10) if rerank == "flashrank" else k,  # reranker potrzebuje szerszej puli kandydatów
    )
    docs = retriever.invoke(query)
    if rerank == "flashrank":
        docs = list(flashrank_reranker(k).compress_documents(docs, query))
    return docs[:k]
