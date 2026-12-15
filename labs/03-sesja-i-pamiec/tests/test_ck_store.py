#!/usr/bin/env python3

import asyncio
from datetime import datetime

import pytest
from chatkit.store import NotFoundError
from chatkit.types import (
    AssistantMessageContent, AssistantMessageItem, InferenceOptions, ThreadMetadata, UserMessageItem,
    UserMessageTextContent,
)

from chatkit_app.context import CkRequestContext
from chatkit_app.store import SqliteStore
from rbac import PermissionDenied
from tests.conftest import ANNA, EMP1, JAN


def ctx_for(svc, actor) -> CkRequestContext:
    return CkRequestContext(user=svc.users.get_user(actor.user_id), actor=actor, svc=svc)


@pytest.fixture
def store(db) -> SqliteStore:
    return SqliteStore(db)


def thread(store, ctx, tid="thr_1") -> ThreadMetadata:
    t = ThreadMetadata(id=tid, created_at=datetime.now(), title="Test")
    asyncio.run(store.save_thread(t, ctx))
    return t


def user_msg(tid, mid, text) -> UserMessageItem:
    return UserMessageItem(
        id=mid, thread_id=tid, created_at=datetime.now(),
        content=[UserMessageTextContent(text=text)], inference_options=InferenceOptions(),
    )


def bot_msg(tid, mid, text) -> AssistantMessageItem:
    return AssistantMessageItem(
        id=mid, thread_id=tid, created_at=datetime.now(), content=[AssistantMessageContent(text=text)]
    )


def test_items_roundtrip_and_pagination(svc, store):
    ctx = ctx_for(svc, ANNA)
    thread(store, ctx)
    for i in range(5):
        asyncio.run(store.add_thread_item("thr_1", user_msg("thr_1", f"m{i}", f"wiadomość {i}"), ctx))
    page = asyncio.run(store.load_thread_items("thr_1", None, 3, "asc", ctx))
    assert [i.id for i in page.data] == ["m0", "m1", "m2"] and page.has_more and page.after == "m2"
    rest = asyncio.run(store.load_thread_items("thr_1", page.after, 3, "asc", ctx))
    assert [i.id for i in rest.data] == ["m3", "m4"] and not rest.has_more
    newest = asyncio.run(store.load_thread_items("thr_1", None, 2, "desc", ctx))
    assert [i.id for i in newest.data] == ["m4", "m3"]


def test_threads_are_isolated_between_users(svc, store):
    anna, jan = ctx_for(svc, ANNA), ctx_for(svc, JAN)
    thread(store, anna, "thr_a")
    asyncio.run(store.add_thread_item("thr_a", user_msg("thr_a", "m1", "tajne"), anna))
    assert [t.id for t in asyncio.run(store.load_threads(10, None, "desc", anna)).data] == ["thr_a"]
    assert asyncio.run(store.load_threads(10, None, "desc", jan)).data == []
    with pytest.raises(NotFoundError):
        asyncio.run(store.load_thread("thr_a", jan))
    with pytest.raises(NotFoundError):
        asyncio.run(store.add_thread_item("thr_a", user_msg("thr_a", "m2", "włamanie"), jan))
    with pytest.raises(NotFoundError):
        asyncio.run(store.save_thread(ThreadMetadata(id="thr_a", created_at=datetime.now(), title="x"), jan))


def test_metadata_and_title_persist(svc, store):
    ctx = ctx_for(svc, ANNA)
    t = thread(store, ctx)
    t.metadata = {"facts": {"active_order_id": 1006}}
    t.title = "Nowy tytuł"
    asyncio.run(store.save_thread(t, ctx))
    loaded = asyncio.run(store.load_thread("thr_1", ctx))
    assert loaded.metadata["facts"]["active_order_id"] == 1006 and loaded.title == "Nowy tytuł"


def test_search_scopes_by_role(svc, store):
    anna, jan, emp = ctx_for(svc, ANNA), ctx_for(svc, JAN), ctx_for(svc, EMP1)
    thread(store, anna, "thr_a")
    thread(store, jan, "thr_j")
    asyncio.run(store.add_thread_item("thr_a", user_msg("thr_a", "a1", "Gdzie jest moja paczka"), anna))
    asyncio.run(store.add_thread_item("thr_j", bot_msg("thr_j", "j1", "Twoja paczka jest w drodze"), jan))
    own = store.search(ANNA, "paczka")
    assert [h["chat_id"] for h in own] == ["thr_a"]
    assert {h["chat_id"] for h in store.search(EMP1, "paczka")} == {"thr_a", "thr_j"}
    assert [h["chat_id"] for h in store.search(EMP1, "paczka", user_id=2)] == ["thr_j"]
    with pytest.raises(PermissionDenied):
        store.search(ANNA, "paczka", user_id=2)
    assert store.search(ANNA, "paczka", exclude_thread_id="thr_a") == []
    assert emp  # kontekst pracownika zbudowany


def test_delete_thread_removes_items_and_index(svc, store):
    ctx = ctx_for(svc, ANNA)
    thread(store, ctx)
    asyncio.run(store.add_thread_item("thr_1", user_msg("thr_1", "m1", "reklamacja myszki"), ctx))
    asyncio.run(store.delete_thread("thr_1", ctx))
    assert store.search(ANNA, "reklamacja") == []
    with pytest.raises(NotFoundError):
        asyncio.run(store.load_thread("thr_1", ctx))
