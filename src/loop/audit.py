"""统一结构化审计。

四层共用同一事件结构，便于前端时间线与测试断言。
所有主体（令牌 / 公钥 / PSK）只记录哈希前缀，绝不落明文。
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def fingerprint(value: str | None) -> str:
    """返回稳定的短哈希指纹；空值返回 none。"""
    if not value:
        return "none"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


def redact(value: str | None, prefix: str) -> str:
    """脱敏主体表示，如 token:sha256:ab12cd34。"""
    if not value:
        return f"{prefix}:none"
    return f"{prefix}:sha256:{fingerprint(value)}"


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
    """内存环形缓冲 + 可选 JSONL 落盘；线程安全。"""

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
                detail=detail,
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
