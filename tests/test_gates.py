"""Tests for the explicit human-gate decision store."""

from __future__ import annotations

import asyncio
import time

from loop.audit import fingerprint
from loop.gates import GateDecisionStore


def test_gate_decision_is_explicit_and_subject_bound() -> None:
    store = GateDecisionStore(timeout=1.0)
    store.request("run-1", "before_dispatch", "alice")

    assert store.decide("run-1", "before_dispatch", "bob", True) is False
    assert store.decide("missing", "before_dispatch", "alice", True) is False
    assert store.decide("run-1", "before_dispatch", "alice", True) is True
    assert store.decide("run-1", "before_dispatch", "alice", False) is False
    assert asyncio.run(store.wait("run-1", "before_dispatch", "alice")) is True
    assert store.decide("run-1", "before_dispatch", "alice", True) is False


def test_gate_wait_fails_closed_on_missing_subject_and_timeout() -> None:
    store = GateDecisionStore(timeout=0.01)
    assert asyncio.run(store.wait("run-1", "before_report", "alice")) is False

    store.request("run-1", "before_report", "alice")
    assert asyncio.run(store.wait("run-1", "before_report", "bob")) is False
    assert asyncio.run(store.wait("run-1", "before_report", "alice")) is False


def test_gate_rejection_is_not_approval() -> None:
    store = GateDecisionStore(timeout=1.0)
    store.request("run-1", "before_ingest", "alice")
    store.decide("run-1", "before_ingest", "alice", False)
    assert asyncio.run(store.wait("run-1", "before_ingest", "alice")) is False


def test_gate_decisions_are_audited_without_plaintext() -> None:
    events: list[dict] = []
    store = GateDecisionStore(timeout=0.01, audit=lambda **kwargs: events.append(kwargs))
    store.request("run-secret", "before_dispatch", "alice-secret")
    assert store.decide("run-secret", "before_dispatch", "alice-secret", True) is True
    assert asyncio.run(store.wait("run-secret", "before_dispatch", "alice-secret")) is True
    store.request("timeout-run", "before_report", "bob-secret")
    assert asyncio.run(store.wait("timeout-run", "before_report", "bob-secret")) is False

    assert [event["action"] for event in events] == [
        "decision:before_dispatch",
        "timeout:before_report",
    ]
    assert [event["decision"] for event in events] == ["allow", "deny"]
    assert all(event["layer"] == "gate" for event in events)
    assert all(event["subject"].startswith("subject:sha256:") for event in events)
    assert events[0]["detail"]["task_id"] == fingerprint("run-secret")
    assert "alice-secret" not in str(events) and "run-secret" not in str(events)


def test_gate_request_does_not_steal_pending_owner() -> None:
    store = GateDecisionStore(timeout=1.0)
    store.request("run-1", "before_dispatch", "alice")
    store.request("run-1", "before_dispatch", "bob")
    assert store.decide("run-1", "before_dispatch", "bob", True) is False
    assert store.decide("run-1", "before_dispatch", "alice", True) is True


def test_gate_store_fails_closed_across_processes(monkeypatch) -> None:
    store = GateDecisionStore(timeout=1.0)
    store.request("run-1", "before_dispatch", "alice")
    monkeypatch.setattr("loop.gates.os.getpid", lambda: store._pid + 1)
    store.request("run-2", "before_dispatch", "alice")
    assert ("run-2", "before_dispatch") not in store._pending
    assert store.decide("run-1", "before_dispatch", "alice", True) is False
    assert asyncio.run(store.wait("run-1", "before_dispatch", "alice")) is False


def test_gate_requests_prune_expired_entries() -> None:
    store = GateDecisionStore(timeout=0.0)
    store.request("old", "before_dispatch", "alice")
    store._pending[("old", "before_dispatch")].created_at = time.time() - 10
    store.request("new", "before_dispatch", "alice")
    assert ("old", "before_dispatch") not in store._pending
    assert ("new", "before_dispatch") in store._pending
