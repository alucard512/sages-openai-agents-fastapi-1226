#!/usr/bin/env python3

import json
import uuid
from datetime import datetime

from chatkit.store import NotFoundError, Store
from chatkit.types import (
    Attachment, AssistantMessageItem, Page, ThreadItem, ThreadMetadata, ThreadStatus, UserMessageItem,
)
from pydantic import TypeAdapter

from chatkit_app.context import CkRequestContext
from db import Database, now
from rbac import Actor
from services.chats import fts_query

ITEM_ADAPTER = TypeAdapter(ThreadItem)
STATUS_ADAPTER = TypeAdapter(ThreadStatus)


def item_text(item: ThreadItem) -> str:
    """Tekst wiadomości do indeksu FTS (widgety, workflow i ukryty kontekst nie są wyszukiwane)."""
    if isinstance(item, UserMessageItem):
        return " ".join(c.text for c in item.content if getattr(c, "text", None))
    if isinstance(item, AssistantMessageItem):
        return " ".join(c.text for c in item.content)
    return ""


class SqliteStore(Store[CkRequestContext]):
    """Magazyn wątków ChatKit w SQLite (tabele ck_*, ten sam plik co reszta danych).

    Każda metoda filtruje po właścicielu z kontekstu żądania - cudzy wątek wygląda jak nieistniejący (NotFoundError).
    """

    def __init__(self, db: Database) -> None:
        self.db = db

    # --- identyfikatory ---
    def generate_thread_id(self, context: CkRequestContext) -> str:
        return f"thr_{uuid.uuid4().hex[:12]}"

    def generate_item_id(self, item_type, thread: ThreadMetadata, context: CkRequestContext) -> str:
        return f"{item_type}_{uuid.uuid4().hex[:12]}"

    # --- wątki ---
    @staticmethod
    def _thread(row) -> ThreadMetadata:
        return ThreadMetadata(
            id=row["id"],
            title=row["title"],
            created_at=datetime.fromisoformat(row["created_at"]),
            status=STATUS_ADAPTER.validate_json(row["status_json"]),
            metadata=json.loads(row["metadata_json"]),
        )

    async def load_thread(self, thread_id: str, context: CkRequestContext) -> ThreadMetadata:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM ck_threads WHERE id = ? AND user_id = ?", (thread_id, context.actor.user_id)
            ).fetchone()
        if row is None:
            raise NotFoundError(thread_id)
        return self._thread(row)

    async def save_thread(self, thread: ThreadMetadata, context: CkRequestContext) -> None:
        ts = now()
        with self.db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO ck_threads (id, user_id, title, status_json, metadata_json, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET title = excluded.title, status_json = excluded.status_json,"
                " metadata_json = excluded.metadata_json, updated_at = excluded.updated_at"
                " WHERE ck_threads.user_id = excluded.user_id",
                (
                    thread.id, context.actor.user_id, thread.title, thread.status.model_dump_json(),
                    json.dumps(thread.metadata, ensure_ascii=False), thread.created_at.isoformat(), ts,
                ),
            )
            if cur.rowcount == 0:  # wątek istnieje, ale ma innego właściciela
                raise NotFoundError(thread.id)

    async def load_threads(
        self, limit: int, after: str | None, order: str, context: CkRequestContext
    ) -> Page[ThreadMetadata]:
        desc = order != "asc"
        sql, params = "SELECT * FROM ck_threads WHERE user_id = ?", [context.actor.user_id]
        if after:
            sql += f" AND seq {'<' if desc else '>'} (SELECT seq FROM ck_threads WHERE id = ? AND user_id = ?)"
            params += [after, context.actor.user_id]
        sql += f" ORDER BY seq {'DESC' if desc else 'ASC'} LIMIT ?"
        params.append(limit + 1)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        has_more = len(rows) > limit
        data = [self._thread(r) for r in rows[:limit]]
        return Page(data=data, has_more=has_more, after=data[-1].id if has_more and data else None)

    async def delete_thread(self, thread_id: str, context: CkRequestContext) -> None:
        await self.load_thread(thread_id, context)  # własność
        with self.db.connect() as conn:
            conn.execute(
                "DELETE FROM ck_items_fts WHERE rowid IN (SELECT seq FROM ck_items WHERE thread_id = ?)", (thread_id,)
            )
            conn.execute("DELETE FROM ck_items WHERE thread_id = ?", (thread_id,))
            conn.execute("DELETE FROM ck_threads WHERE id = ?", (thread_id,))

    # --- elementy wątku ---
    async def load_thread_items(
        self, thread_id: str, after: str | None, limit: int, order: str, context: CkRequestContext
    ) -> Page[ThreadItem]:
        desc = order != "asc"
        sql, params = "SELECT * FROM ck_items WHERE thread_id = ? AND user_id = ?", [thread_id, context.actor.user_id]
        if after:
            sql += f" AND seq {'<' if desc else '>'} (SELECT seq FROM ck_items WHERE id = ? AND thread_id = ?)"
            params += [after, thread_id]
        sql += f" ORDER BY seq {'DESC' if desc else 'ASC'} LIMIT ?"
        params.append(limit + 1)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        has_more = len(rows) > limit
        data = [ITEM_ADAPTER.validate_json(r["data_json"]) for r in rows[:limit]]
        return Page(data=data, has_more=has_more, after=data[-1].id if has_more and data else None)

    def _upsert_item(self, thread_id: str, item: ThreadItem, context: CkRequestContext) -> None:
        user_id = context.actor.user_id
        with self.db.connect() as conn:
            if conn.execute("SELECT 1 FROM ck_threads WHERE id = ? AND user_id = ?", (thread_id, user_id)).fetchone() is None:
                raise NotFoundError(thread_id)
            data = item.model_dump_json()
            row = conn.execute("SELECT seq FROM ck_items WHERE id = ?", (item.id,)).fetchone()
            if row:
                seq = row["seq"]
                conn.execute("UPDATE ck_items SET data_json = ? WHERE seq = ? AND user_id = ?", (data, seq, user_id))
                conn.execute("DELETE FROM ck_items_fts WHERE rowid = ?", (seq,))
            else:
                seq = conn.execute(
                    "INSERT INTO ck_items (id, thread_id, user_id, type, data_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (item.id, thread_id, user_id, item.type, data, item.created_at.isoformat()),
                ).lastrowid
            text = item_text(item)
            if text:
                conn.execute("INSERT INTO ck_items_fts (rowid, text) VALUES (?, ?)", (seq, text))
            conn.execute("UPDATE ck_threads SET updated_at = ? WHERE id = ?", (now(), thread_id))

    async def add_thread_item(self, thread_id: str, item: ThreadItem, context: CkRequestContext) -> None:
        self._upsert_item(thread_id, item, context)

    async def save_item(self, thread_id: str, item: ThreadItem, context: CkRequestContext) -> None:
        self._upsert_item(thread_id, item, context)

    async def load_item(self, thread_id: str, item_id: str, context: CkRequestContext) -> ThreadItem:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT data_json FROM ck_items WHERE id = ? AND thread_id = ? AND user_id = ?",
                (item_id, thread_id, context.actor.user_id),
            ).fetchone()
        if row is None:
            raise NotFoundError(item_id)
        return ITEM_ADAPTER.validate_json(row["data_json"])

    async def delete_thread_item(self, thread_id: str, item_id: str, context: CkRequestContext) -> None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT seq FROM ck_items WHERE id = ? AND thread_id = ? AND user_id = ?",
                (item_id, thread_id, context.actor.user_id),
            ).fetchone()
            if row:
                conn.execute("DELETE FROM ck_items_fts WHERE rowid = ?", (row["seq"],))
                conn.execute("DELETE FROM ck_items WHERE seq = ?", (row["seq"],))

    # --- załączniki: poza zakresem (Q3) ---
    async def save_attachment(self, attachment: Attachment, context: CkRequestContext) -> None:
        raise NotImplementedError("Załączniki nie są obsługiwane w tej wersji.")

    async def load_attachment(self, attachment_id: str, context: CkRequestContext) -> Attachment:
        raise NotFoundError(attachment_id)

    async def delete_attachment(self, attachment_id: str, context: CkRequestContext) -> None:
        raise NotImplementedError("Załączniki nie są obsługiwane w tej wersji.")

    # --- poza interfejsem Store: wyszukiwanie rozmów (jak ChatService.search, ale po wątkach ChatKit) ---
    def search(
        self, actor: Actor, query: str, user_id: int | None = None,
        exclude_thread_id: str | None = None, limit: int = 5, offset: int = 0,
    ) -> list[dict]:
        """Klient szuka tylko we własnych rozmowach; cudzy user_id (lub wszyscy) wymaga chats:read_all."""
        if user_id is not None and user_id != actor.user_id:
            actor.require("chats:read_all")
        elif user_id is None and not actor.can("chats:read_all"):
            actor.require("chats:read_own")
        match = fts_query(query)
        if match is None:
            return []
        sql = (
            "SELECT i.thread_id AS chat_id, t.title, i.user_id, i.type AS role, i.created_at,"
            " snippet(ck_items_fts, 0, '[', ']', '…', 12) AS snippet"
            " FROM ck_items_fts JOIN ck_items i ON i.seq = ck_items_fts.rowid"
            " JOIN ck_threads t ON t.id = i.thread_id WHERE ck_items_fts MATCH ?"
        )
        params: list = [match]
        scope = user_id if user_id is not None else (None if actor.can("chats:read_all") else actor.user_id)
        if scope is not None:
            sql += " AND i.user_id = ?"
            params.append(scope)
        if exclude_thread_id:
            sql += " AND i.thread_id != ?"
            params.append(exclude_thread_id)
        sql += " ORDER BY bm25(ck_items_fts) LIMIT ? OFFSET ?"
        params += [max(1, min(limit, 20)), max(0, offset)]
        with self.db.connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]
