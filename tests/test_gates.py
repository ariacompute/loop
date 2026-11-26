"""Tests for the explicit human-gate decision store."""

from __future__ import annotations

import asyncio
import time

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


def test_gate_requests_prune_expired_entries() -> None:
    store = GateDecisionStore(timeout=0.0)
    store.request("old", "before_dispatch", "alice")
    store._pending[("old", "before_dispatch")].created_at = time.time() - 10
    store.request("new", "before_dispatch", "alice")
    assert ("old", "before_dispatch") not in store._pending
    assert ("new", "before_dispatch") in store._pending
