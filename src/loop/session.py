"""Server-side sessions and auth staging (PoC-grade, in-memory implementation)."""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field


@dataclass
class SessionState:
    session_id: str
    access_token: str
    scopes: tuple[str, ...] = ()
    subject: str = ""
    expires_at: float = 0.0
    refresh_token: str | None = None
    jti: str | None = None
    revoked: bool = False
    created_at: float = field(default_factory=time.time)

    def is_expired(self, skew: int = 5) -> bool:
        if self.expires_at <= 0:
            return False
        return time.time() >= (self.expires_at - skew)


@dataclass
class PendingAuth:
    state: str
    verifier: str
    scopes: tuple[str, ...]
    created_at: float = field(default_factory=time.time)
    nonce: str | None = None


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, SessionState] = {}

    def create(
        self,
        *,
        access_token: str,
        scopes: tuple[str, ...],
        subject: str,
        expires_at: float,
        refresh_token: str | None = None,
        jti: str | None = None,
    ) -> SessionState:
        session = SessionState(
            session_id=secrets.token_urlsafe(24),
            access_token=access_token,
            scopes=scopes,
            subject=subject,
            expires_at=expires_at,
            refresh_token=refresh_token,
            jti=jti,
        )
        with self._lock:
            self._items[session.session_id] = session
        return session

    def get(self, session_id: str | None) -> SessionState | None:
        if not session_id:
            return None
        with self._lock:
            return self._items.get(session_id)

    def drop(self, session_id: str | None) -> None:
        if not session_id:
            return
        with self._lock:
            self._items.pop(session_id, None)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


class PendingStore:
    def __init__(self, ttl: float = 600.0) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, PendingAuth] = {}
        self._ttl = ttl

    def add(self, pending: PendingAuth) -> None:
        with self._lock:
            self._purge_locked()
            self._items[pending.state] = pending

    def pop(self, state: str | None) -> PendingAuth | None:
        if not state:
            return None
        with self._lock:
            self._purge_locked()
            return self._items.pop(state, None)

    def _purge_locked(self) -> None:
        now = time.time()
        expired = [
            key for key, item in self._items.items() if now - item.created_at > self._ttl
        ]
        for key in expired:
            self._items.pop(key, None)
