#!/usr/bin/env python3

def test_auth_session_lifecycle(auth_sessions):
    token = auth_sessions.create(1)
    assert auth_sessions.get_user_id(token) == 1
    auth_sessions.delete(token)
    assert auth_sessions.get_user_id(token) is None


def test_auth_session_unknown_or_missing_token(auth_sessions):
    assert auth_sessions.get_user_id("nieznany") is None
    assert auth_sessions.get_user_id(None) is None
    auth_sessions.delete(None)  # bez błędu


def test_auth_tokens_are_unique(auth_sessions):
    assert auth_sessions.create(1) != auth_sessions.create(1)


def test_history_isolated_per_user(histories):
    histories.save(1, "s1", [{"role": "user", "content": "tajne"}])
    assert histories.get(2, "s1") == []  # ten sam session_id, inny użytkownik
    assert histories.get(1, "s1") == [{"role": "user", "content": "tajne"}]


def test_history_get_returns_copy(histories):
    histories.save(1, "s1", [{"role": "user", "content": "a"}])
    histories.get(1, "s1").append({"role": "user", "content": "b"})
    assert len(histories.get(1, "s1")) == 1
