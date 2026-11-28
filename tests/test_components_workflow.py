"""Tests for the workflow state machine and non-skippable gates."""

from __future__ import annotations

import pytest

from loop.audit import AuditLog, fingerprint
from loop.components.workflow import (
    BEFORE_DISPATCH,
    BEFORE_INGEST,
    BEFORE_REPORT,
    GATES,
    Workflow,
)
from loop.errors import GATE_REJECTED, GATE_REQUIRED, LoopError


def test_gate_constants():
    assert GATES == (BEFORE_DISPATCH, BEFORE_REPORT, BEFORE_INGEST)


def test_workflow_full_happy_path():
    wf = Workflow(task_id="t1")
    wf.start()
    result = wf.evaluate_gate(BEFORE_DISPATCH, approved=True)
    assert result.passed is True
    assert result.to_dict()["reason_code"] == "OK"
    assert wf.approved[BEFORE_DISPATCH] is True
    assert wf.finish() == "completed"
    assert wf.snapshot()["state"] == "completed"


def test_workflow_forced_gate_parks_and_records_audit(tmp_path):
    audit = AuditLog(str(tmp_path / "a.jsonl"))
    wf = Workflow(task_id="t2", audit=audit)
    wf.start()
    with pytest.raises(LoopError) as exc:
        wf.evaluate_gate(BEFORE_REPORT, approved=False, requires_gate=True)
    assert exc.value.code == GATE_REQUIRED
    assert wf.state == "input-required"
    assert wf.resume(approved=True, note="人工修正") == "working"
    assert any("note:" in h for h in wf.history)
    event = audit.recent(1)[0]
    assert event.reason_code == GATE_REQUIRED
    assert event.subject == fingerprint("t2")
    assert event.detail is not None
    assert event.detail["task_id"] == fingerprint("t2")
    assert "t2" not in str(event.to_dict())


def test_workflow_rejection_without_forced_gate():
    wf = Workflow(task_id="t3")
    wf.start()
    with pytest.raises(LoopError) as exc:
        wf.evaluate_gate(BEFORE_INGEST, approved=False, requires_gate=False)
    assert exc.value.code == GATE_REJECTED
    assert wf.state == "working"


def test_workflow_resume_rejection_cancels():
    wf = Workflow(task_id="t4")
    wf.start()
    wf.park()
    assert wf.resume(approved=False) == "canceled"


def test_workflow_resume_without_note():
    wf = Workflow(task_id="t6")
    wf.start()
    wf.park()
    assert wf.resume() == "working"
    assert not any(history.startswith("note:") for history in wf.history)


def test_workflow_invalid_gate_and_invalid_transitions():
    wf = Workflow(task_id="t5")
    with pytest.raises(LoopError):
        wf.evaluate_gate("nope", approved=True)
    with pytest.raises(LoopError):
        wf.park()
    with pytest.raises(LoopError):
        wf.resume()
    wf.start()
    with pytest.raises(LoopError):
        wf.park()
        wf.park()
    wf2 = Workflow(task_id="t6")
    with pytest.raises(LoopError):
        wf2.finish()
    with pytest.raises(LoopError):
        wf2.fail()
    wf2.start()
    assert wf2.fail() == "failed"
    with pytest.raises(LoopError):
        wf2.start()


def test_auto_approve_still_records_but_does_not_skip():
    wf = Workflow(task_id="t7")
    wf.start()
    result = wf.evaluate_gate(BEFORE_DISPATCH, approved=True, auto_approve=True)
    assert result.passed is True
    assert BEFORE_DISPATCH in wf.approved
