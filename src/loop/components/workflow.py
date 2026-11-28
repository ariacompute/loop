"""Task state machine with three non-skippable human-in-the-loop gates (GA-02).

The gates (before dispatch / before report / before ingest) are the platform
abstraction of the integrations solution's three 人工闸口. They cannot be disabled by
a plugin: a gate is always evaluated and always recorded.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..audit import AuditLog, fingerprint
from ..errors import GATE_REJECTED, GATE_REQUIRED, LoopError

SUBMITTED = "submitted"
WORKING = "working"
INPUT_REQUIRED = "input-required"
COMPLETED = "completed"
FAILED = "failed"
CANCELED = "canceled"

BEFORE_DISPATCH = "before_dispatch"
BEFORE_REPORT = "before_report"
BEFORE_INGEST = "before_ingest"
GATES: tuple[str, ...] = (BEFORE_DISPATCH, BEFORE_REPORT, BEFORE_INGEST)

_ALLOWED: dict[str, frozenset[str]] = {
    SUBMITTED: frozenset({WORKING, CANCELED}),
    WORKING: frozenset({INPUT_REQUIRED, COMPLETED, FAILED, CANCELED}),
    INPUT_REQUIRED: frozenset({WORKING, CANCELED}),
    COMPLETED: frozenset(),
    FAILED: frozenset(),
    CANCELED: frozenset(),
}


@dataclass(frozen=True)
class GateResult:
    gate: str
    passed: bool
    state: str
    reason_code: str

    def to_dict(self) -> dict[str, object]:
        return {
            "gate": self.gate,
            "passed": self.passed,
            "state": self.state,
            "reason_code": self.reason_code,
        }


@dataclass
class Workflow:
    """A single task's state plus its gate history.

    ``auto_approve`` is a test/demo convenience: it still *records* the gate and
    transitions through ``input-required`` semantics logically; it never removes
    the gate from the state machine.
    """

    task_id: str
    audit: AuditLog | None = None
    state: str = SUBMITTED
    history: list[str] = field(default_factory=list)
    approved: dict[str, bool] = field(default_factory=dict)

    def can_transition(self, target: str) -> bool:
        return target in _ALLOWED.get(self.state, frozenset())

    def start(self) -> None:
        if not self.can_transition(WORKING):
            raise LoopError(GATE_REQUIRED, f"cannot start from state {self.state}")
        self.state = WORKING
        self.history.append(WORKING)

    def park(self) -> str:
        """Enter the HITL wait state; only legal from working."""
        if not self.can_transition(INPUT_REQUIRED):
            raise LoopError(GATE_REQUIRED, f"cannot park from state {self.state}")
        self.state = INPUT_REQUIRED
        self.history.append(INPUT_REQUIRED)
        return self.state

    def resume(self, approved: bool = True, note: str = "") -> str:
        """Human decision resumes the task back to working (or cancels it)."""
        if self.state != INPUT_REQUIRED:
            raise LoopError(GATE_REQUIRED, "resume requires input-required state")
        if not approved:
            self.state = CANCELED
            self.history.append(CANCELED)
            return self.state
        if note:
            self.history.append(f"note:{note[:200]}")
        self.state = WORKING
        self.history.append(WORKING)
        return self.state

    def evaluate_gate(
        self,
        gate: str,
        *,
        approved: bool,
        requires_gate: bool = True,
        auto_approve: bool = False,
    ) -> GateResult:
        """Evaluate a gate; a low-confidence/degraded answer always forces HITL."""
        if gate not in GATES:
            raise LoopError(GATE_REQUIRED, f"unknown gate {gate}")
        forced = requires_gate and not auto_approve
        if forced and not approved:
            self._record(gate, "deny", GATE_REQUIRED)
            self.park()
            raise LoopError(GATE_REQUIRED, f"{gate} requires explicit human approval")
        if not approved:
            self._record(gate, "deny", GATE_REJECTED)
            raise LoopError(GATE_REJECTED, f"{gate} rejected by human")
        self.approved[gate] = True
        self._record(gate, "allow", "OK")
        return GateResult(gate=gate, passed=True, state=self.state, reason_code="OK")

    def _record(self, gate: str, decision: str, reason_code: str) -> None:
        self.history.append(f"{gate}:{decision}")
        if self.audit is not None:
            self.audit.record(
                layer="workflow",
                action=f"gate:{gate}",
                decision=decision,
                subject=fingerprint(self.task_id),
                reason_code=reason_code,
                detail={"task_id": fingerprint(self.task_id), "gate": gate},
            )

    def finish(self) -> str:
        if not self.can_transition(COMPLETED):
            raise LoopError(GATE_REQUIRED, f"cannot finish from state {self.state}")
        self.state = COMPLETED
        self.history.append(COMPLETED)
        return self.state

    def fail(self) -> str:
        if not self.can_transition(FAILED):
            raise LoopError(GATE_REQUIRED, f"cannot fail from state {self.state}")
        self.state = FAILED
        self.history.append(FAILED)
        return self.state

    def snapshot(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "state": self.state,
            "history": list(self.history),
            "approved": dict(self.approved),
        }
