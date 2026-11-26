"""In-process human-gate decision store.

A gate request is bound to the AG-UI run id and to the authenticated subject.
The SSE run parks on :meth:`GateDecisionStore.wait`; the browser submits the
decision through a separate authenticated endpoint. No approval is implied by
time, by a shared peer key, or by a missing decision.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .audit import fingerprint, redact
from .errors import GATE_REJECTED, GATE_REQUIRED

DEFAULT_GATE_TIMEOUT = 60.0
GateAudit = Callable[..., None]


@dataclass
class _PendingGate:
    subject: str
    created_at: float = field(default_factory=time.time)
    event: asyncio.Event = field(default_factory=asyncio.Event)
    approved: bool | None = None


class GateDecisionStore:
    """Small TTL-bounded store for explicit, per-run human gate decisions."""

    def __init__(
        self, *, timeout: float = DEFAULT_GATE_TIMEOUT, audit: GateAudit | None = None
    ) -> None:
        self.timeout = timeout
        self._audit = audit
        self._pending: dict[tuple[str, str], _PendingGate] = {}

    def _record(
        self,
        action: str,
        task_id: str,
        gate: str,
        subject: str,
        decision: str,
        reason_code: str,
    ) -> None:
        """Write an attributed audit event; never persist plaintext ids or subjects."""
        if self._audit is not None:
            self._audit(
                layer="gate",
                action=action,
                decision=decision,
                subject=redact(subject, "subject"),
                reason_code=reason_code,
                detail={"task_id": fingerprint(task_id), "gate": gate},
            )

    def _prune(self) -> None:
        deadline = time.time() - max(self.timeout, 0.0) * 2
        for key, pending in list(self._pending.items()):
            if pending.created_at < deadline:
                self._pending.pop(key, None)

    def request(self, task_id: str, gate: str, subject: str) -> None:
        """Register a pending gate without letting another request steal its owner."""
        self._prune()
        key = (task_id, gate)
        pending = self._pending.get(key)
        if pending is not None and pending.approved is None:
            return
        self._pending[key] = _PendingGate(subject=subject)

    def decide(self, task_id: str, gate: str, subject: str, approved: bool) -> bool:
        """Record an explicit decision; only the requesting subject may decide."""
        pending = self._pending.get((task_id, gate))
        if pending is None or pending.subject != subject or pending.approved is not None:
            return False
        pending.approved = approved
        pending.event.set()
        self._record(
            f"decision:{gate}",
            task_id,
            gate,
            subject,
            "allow" if approved else "deny",
            "OK" if approved else GATE_REJECTED,
        )
        return True

    async def wait(self, task_id: str, gate: str, subject: str) -> bool:
        """Wait for an explicit decision. Timeout and missing requests fail closed."""
        pending = self._pending.get((task_id, gate))
        if pending is None or pending.subject != subject:
            return False
        try:
            await asyncio.wait_for(pending.event.wait(), timeout=self.timeout)
        except TimeoutError:
            pending.approved = False
            self._record(
                f"timeout:{gate}", task_id, gate, subject, "deny", GATE_REQUIRED
            )
        finally:
            self._pending.pop((task_id, gate), None)
        return bool(pending.approved)
