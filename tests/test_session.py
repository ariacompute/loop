"""Sessions, pending auth and revocation registry."""

from __future__ import annotations

import time

from loop.session import PendingAuth, PendingStore, SessionState, SessionStore


def test_session_state_expiry() -> None:
    s = SessionState(session_id="x", access_token="t", expires_at=0.0)
    assert s.is_expired() is False  # expires_at <= 0 means no expiry
    s.expires_at = time.time() + 100
    assert s.is_expired() is False
    s.expires_at = time.time() - 100
    assert s.is_expired() is True


def test_session_store() -> None:
    store = SessionStore()
    assert store.get(None) is None
    assert store.get("missing") is None

    session = store.create(
        access_token="tok", scopes=("mcp:read",), subject="alice",
        expires_at=time.time() + 60, jti="j1",
    )
    assert store.get(session.session_id) is session
    store.drop(session.session_id)
    assert store.get(session.session_id) is None
    store.drop(None)  # no-op

    s2 = store.create(access_token="t2", scopes=(), subject="b", expires_at=0.0)
    assert store.get(s2.session_id) is not None
    store.clear()
    assert store.get(s2.session_id) is None


def test_pending_store_purge_and_pop() -> None:
    store = PendingStore(ttl=600.0)
    old = PendingAuth(state="old", verifier="v", scopes=())
    old.created_at = time.time() - 1000
    store._items["old"] = old  # type: ignore[attr-defined]
    store.add(PendingAuth(state="new", verifier="v2", scopes=("mcp:read",)))
    # adding triggers purge: the stale entry is removed
    assert store.pop("old") is None
    assert store.pop("new") is not None

    assert store.pop(None) is None
