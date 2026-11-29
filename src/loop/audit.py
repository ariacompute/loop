"""Unified structured auditing.

All four layers share one event structure, for easy front-end timelines and test assertions.
All subjects (token / public key / PSK) are recorded only as hash prefixes; plaintext is never persisted.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def fingerprint(value: str | None) -> str:
    """Return a stable short hash fingerprint; empty value returns none."""
    if not value:
        return "none"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


def redact(value: str | None, prefix: str) -> str:
    """Redacted subject representation, e.g. token:sha256:ab12cd34."""
    if not value:
        return f"{prefix}:none"
    return f"{prefix}:sha256:{fingerprint(value)}"


SENSITIVE_DETAIL_KEYS = {
    "subject": "subject",
    "jti": "jti",
    "token": "token",
    "access_token": "token",
    "refresh_token": "token",
    "peer": "peer",
    "peer_key": "peer",
    "peer_pubkey": "peer",
    "public_key": "peer",
    "psk": "psk",
    "secret": "secret",
    "dsn": "dsn",
    "bearer": "bearer",
    "address": "address",
    "tc_address": "address",
    "task_id": "task",
}
# A bare 8-hex value is only unambiguous for task ids (fingerprint() output).
# Every other sensitive key must already carry its own prefix to skip re-hashing;
# otherwise an 8-hex subject / jti / PSK would pass through in plaintext.
_TASK_FINGERPRINT_PATTERN = re.compile(r"^(?:[a-z][a-z0-9_-]*:sha256:)?[0-9a-f]{8}$")
_PREFIXED_FINGERPRINT_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*:sha256:[0-9a-f]{8}$")


def _redact_detail_value(value: Any, prefix: str) -> str:
    text = None if value is None else str(value)
    if text is not None:
        if prefix == "task" and _TASK_FINGERPRINT_PATTERN.fullmatch(text):
            return text
        if prefix != "task" and _PREFIXED_FINGERPRINT_PATTERN.fullmatch(text):
            return text
    if prefix == "task":
        return fingerprint(text)
    return redact(text, prefix)


def _redact_detail_node(node: Any) -> Any:
    if isinstance(node, dict):
        redacted: dict[Any, Any] = {}
        for key, value in node.items():
            prefix = SENSITIVE_DETAIL_KEYS.get(str(key).lower())
            redacted[key] = (
                _redact_detail_value(value, prefix) if prefix else _redact_detail_node(value)
            )
        return redacted
    if isinstance(node, list):
        return [_redact_detail_node(item) for item in node]
    return node


def redact_detail(detail: dict[str, Any] | None) -> dict[str, Any]:
    """Hash sensitive detail values before they reach memory or JSONL storage."""
    if detail is None:
        return {}
    return _redact_detail_node(detail)


@dataclass(frozen=True)
class AuditEvent:
    layer: str
    action: str
    decision: str
    subject: str
    reason_code: str
    ts: str = field(default_factory=utc_now)
    seq: int = 0
    detail: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts,
            "seq": self.seq,
            "layer": self.layer,
            "action": self.action,
            "decision": self.decision,
            "subject": self.subject,
            "reason_code": self.reason_code,
            "detail": self.detail or {},
        }


class AuditLog:
    """In-memory ring buffer + optional JSONL persistence; thread-safe."""

    def __init__(self, path: str | None = None, capacity: int = 800) -> None:
        self._path = Path(path) if path else None
        self._events: deque[AuditEvent] = deque(maxlen=capacity)
        self._lock = threading.Lock()
        self._seq = 0
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        layer: str,
        action: str,
        decision: str,
        subject: str,
        reason_code: str,
        detail: dict[str, Any] | None = None,
    ) -> AuditEvent:
        with self._lock:
            self._seq += 1
            event = AuditEvent(
                layer=layer,
                action=action,
                decision=decision,
                subject=subject,
                reason_code=reason_code,
                seq=self._seq,
                detail=redact_detail(detail),
            )
            self._events.append(event)
            if self._path is not None:
                with self._path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")
            return event

    def since(self, seq: int) -> list[AuditEvent]:
        with self._lock:
            return [event for event in self._events if event.seq > seq]

    def recent(self, limit: int = 50) -> list[AuditEvent]:
        with self._lock:
            items = list(self._events)
        return items[-limit:]

    @property
    def last_seq(self) -> int:
        with self._lock:
            return self._seq
