"""Tests for the two-level Harness² recursion engine."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from loop.audit import AuditLog
from loop.contracts.storage import InMemoryEventSource, InMemoryGraphStore, InMemoryKnowledgeStore
from loop.errors import HARNESS_INVALID, HARNESS_RUN_NOT_FOUND, LoopError
from loop.harness import HarnessEngine, HarnessStore, MockProvider, OptimizationRequest
from loop.harness.engine import adoption_envelope
from loop.harness.executor import ExecutionEvidence, Sample, Task
from loop.harness.library import ExperienceIndexer, read_entries
from loop.harness.versions import safe_name


class QueueExecutor:
    def __init__(self, evidences: list[ExecutionEvidence]) -> None:
        self.evidences = list(evidences)
        self.default = evidences[-1]
        self.calls = 0

    async def run(self, task: Task, harness: object) -> ExecutionEvidence:
        self.calls += 1
        if self.evidences:
            return self.evidences.pop(0)
        return self.default


class ConcurrencyExecutor:
    """Records the peak number of overlapping probe executions."""

    def __init__(self) -> None:
        self.active = 0
        self.peak = 0

    async def run(self, task: Task, harness: object) -> ExecutionEvidence:
        self.active += 1
        self.peak = max(self.peak, self.active)
        await asyncio.sleep(0)
        self.active -= 1
        return _ev(0.7)


def _ev(f1: float) -> ExecutionEvidence:
    return ExecutionEvidence(f1, f1, f1, 10, 10)


def _task() -> Task:
    return Task("task-1", (Sample("a", "problem"), Sample("b", "normal")), "ops")


def _engine(tmp_path: Path, evidences: list[ExecutionEvidence], *, audit: AuditLog | None = None, indexer: ExperienceIndexer | None = None) -> HarnessEngine:
    return HarnessEngine(
        store=HarnessStore(tmp_path / "harness"),
        provider=MockProvider(),
        executor=QueueExecutor(evidences),  # type: ignore[arg-type]
        audit=audit,
        indexer=indexer,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "optimization",
    [
        OptimizationRequest(task=_task(), k=0),
        OptimizationRequest(task=_task(), k=6),
        OptimizationRequest(task=_task(), mode="bogus"),
        OptimizationRequest(task=_task(), rounds=0),
        OptimizationRequest(task=_task(), max_concurrency=0),
    ],
)
async def test_optimize_validation(tmp_path: Path, optimization: OptimizationRequest) -> None:
    with pytest.raises(LoopError) as exc:
        await _engine(tmp_path, [_ev(0.5)]).optimize(optimization)
    assert exc.value.code == HARNESS_INVALID


@pytest.mark.asyncio
@pytest.mark.parametrize(("mode", "parallel"), [("parallel", True), ("serial", False)])
async def test_probe_mode_controls_concurrency(
    tmp_path: Path, mode: str, parallel: bool
) -> None:
    executor = ConcurrencyExecutor()
    engine = HarnessEngine(
        store=HarnessStore(tmp_path / "harness"),
        provider=MockProvider(),
        executor=executor,  # type: ignore[arg-type]
    )
    run = await engine.optimize(
        OptimizationRequest(task=_task(), k=2, mode=mode, auto_approve=True)
    )
    assert run.rounds
    assert (executor.peak > 1) is parallel


@pytest.mark.asyncio
async def test_optimize_retains_without_gain(tmp_path: Path) -> None:
    audit = AuditLog()
    engine = _engine(tmp_path, [_ev(0.5), _ev(0.5), _ev(0.5), _ev(0.5)], audit=audit)
    run = await engine.optimize(OptimizationRequest(task=_task(), auto_approve=True))
    assert run.status == "retained"
    assert run.final_version == "base"
    assert run.rounds[0].reason_code == "NO_GAIN"
    assert run.to_dict()["rounds"][0]["adopted"] is False
    assert engine.get_run(run.run_id) == run
    assert engine.list_runs() == (run.run_id,)
    with pytest.raises(LoopError) as exc:
        engine.get_run("missing")
    assert exc.value.code == HARNESS_RUN_NOT_FOUND
    assert {event.action for event in audit.recent()} >= {"base", "probe", "compose", "adopt", "reflect"}


@pytest.mark.asyncio
async def test_optimize_adopts_and_indexes(tmp_path: Path) -> None:
    audit = AuditLog()
    indexer = ExperienceIndexer(
        InMemoryKnowledgeStore(), InMemoryGraphStore(), InMemoryEventSource()
    )
    engine = _engine(tmp_path, [_ev(0.4), _ev(0.7), _ev(0.75), _ev(0.9)], audit=audit, indexer=indexer)
    request = OptimizationRequest(task=_task(), k=1, mode="parallel", rounds=2, auto_approve=True)
    run = await engine.optimize(request)
    assert run.status == "completed"
    assert run.rounds[0].adopted is True
    assert run.final_version.startswith("h-r")
    assert safe_name(run.final_version) == run.final_version
    assert engine.store.current_version() == run.final_version
    assert run.final_version in engine.store.list_versions()
    assert len(read_entries(engine.store)) == 1
    assert any(event.action == "promote" for event in audit.recent()) is False
    assert "harness" in {event.layer for event in audit.recent()}


@pytest.mark.asyncio
async def test_optimize_gate_required(tmp_path: Path) -> None:
    engine = _engine(tmp_path, [_ev(0.9), _ev(0.9), _ev(0.9), _ev(0.91)])
    run = await engine.optimize(OptimizationRequest(task=_task(), auto_approve=False))
    assert run.rounds[0].reason_code == "GATE_REQUIRED"
    assert run.status == "retained"


@pytest.mark.asyncio
async def test_optimize_default_requires_approval(tmp_path: Path) -> None:
    degraded = ExecutionEvidence(0.9, 0.9, 0.9, 8, 10)
    engine = _engine(tmp_path, [_ev(0.4), degraded, degraded, degraded])
    run = await engine.optimize(OptimizationRequest(task=_task()))
    assert run.rounds[0].reason_code == "GATE_REQUIRED"
    assert run.status == "retained"


@pytest.mark.asyncio
async def test_optimize_k5_valid_round(tmp_path: Path) -> None:
    audit = AuditLog()
    engine = _engine(tmp_path, [_ev(0.4)] + [_ev(0.9)] * 10, audit=audit)
    run = await engine.optimize(
        OptimizationRequest(task=_task(), k=5, auto_approve=True)
    )
    assert run.status == "completed"
    assert len(run.rounds[0].candidates) == 2
    assert sum(1 for event in audit.recent() if event.action == "probe") == 10


@pytest.mark.asyncio
async def test_optimize_serial_and_default_paths(tmp_path: Path) -> None:
    engine = _engine(tmp_path, [_ev(0.4), _ev(0.7), _ev(0.7), _ev(0.7), _ev(0.7), _ev(0.9)])
    run = await engine.optimize(
        OptimizationRequest(task=_task(), k=2, mode="serial", auto_approve=True)
    )
    assert run.status == "completed"
    assert len(run.rounds) == 1
    assert len(run.rounds[0].candidates) == 2


def test_adoption_envelope() -> None:
    envelope = adoption_envelope("run-1", "h1", _ev(0.4), _ev(0.9))
    assert envelope.can_finalize()
    assert envelope.requires_gate() is False
    degraded = adoption_envelope("run-1", "h1", _ev(0.4), ExecutionEvidence(0.9, 0.9, 0.9, 8, 10))
    assert degraded.requires_gate() is True
