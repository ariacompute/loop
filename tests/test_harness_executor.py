"""Tests for the deterministic executor and evidence evaluator."""

from __future__ import annotations

import pytest

from loop.errors import HARNESS_EVAL_INVALID, LoopError
from loop.harness.components import HarnessPatch, build_harness
from loop.harness.executor import (
    Disagreement,
    ExecutionEvidence,
    MockExecutor,
    Prediction,
    Sample,
    Task,
    evaluate,
    is_improvement,
)


def _task() -> Task:
    return Task("task-1", (Sample("a", "problem"), Sample("b", "normal")), "ops")


def test_value_objects() -> None:
    sample = Sample("a", "problem", "ctx")
    task = Task("t", (sample,), "ops")
    assert sample.to_dict()["context"] == "ctx"
    assert task.to_dict()["samples"][0]["id"] == "a"
    disagreement = Disagreement("a", "problem", "normal", "why", "miss")
    assert disagreement.to_dict()["kind"] == "miss"
    evidence = ExecutionEvidence(0.5, 0.5, 0.5, 1, 2, (disagreement,), ("tp:1",))
    assert evidence.to_dict()["disagreements"][0]["sample_id"] == "a"
    assert evidence.to_dict()["trace"] == ["tp:1"]


@pytest.mark.asyncio
async def test_mock_executor_is_deterministic_and_harness_sensitive() -> None:
    base = build_harness()
    first = await MockExecutor().run(_task(), base)
    second = await MockExecutor().run(_task(), base)
    assert first == second
    changed = base.clone(version="h2").apply([HarnessPatch("guardrails", "new\n")])
    other = await MockExecutor().run(_task(), changed)
    assert isinstance(other.f1, float)


@pytest.mark.asyncio
async def test_mock_executor_parse_guard() -> None:
    harness = build_harness()
    task = Task("t", (Sample("a", "problem", "unparseable"),))
    broken = await MockExecutor().run(task, harness)
    assert broken.valid_samples == 0
    assert broken.disagreements[0].kind == "format"
    patched = harness.apply(
        [HarnessPatch("systemprompt", harness.components["systemprompt"] + "\nPARSE_GUARD\n")]
    )
    fixed = await MockExecutor().run(task, patched)
    assert fixed.valid_samples == 1
    assert fixed.disagreements == ()
    biased = await MockExecutor(bias="fixed").run(task, patched)
    assert isinstance(biased.f1, float)


def test_evaluate_paths() -> None:
    task = Task("t", (Sample("a", "problem"), Sample("b", "normal")))
    perfect = evaluate(
        task,
        (Prediction("a", "problem", "r1"), Prediction("b", "normal", "r2")),
    )
    assert (perfect.precision, perfect.recall, perfect.f1) == (1.0, 1.0, 1.0)
    assert perfect.disagreements == ()

    wrong = evaluate(task, (Prediction("a", "normal", "r1"), Prediction("b", "problem", "r2")))
    assert {item.kind for item in wrong.disagreements} == {"miss", "false_positive"}

    missing = evaluate(task, (Prediction("b", "normal"),))
    assert missing.disagreements[0].kind == "format"
    assert missing.disagreements[0].predicted == ""
    assert missing.valid_samples == 1

    unparseable = evaluate(task, (Prediction("a", "problem", "bad", False), Prediction("b", "normal")))
    assert unparseable.disagreements[0].reasoning == "bad"

    zeros = evaluate(Task("t", (Sample("b", "normal"),)), (Prediction("b", "normal"),))
    assert zeros.f1 == 0.0


@pytest.mark.parametrize(
    "threshold,min_ratio,drop",
    [(-1.0, 0.8, 0.0), (0.0, -0.1, 0.0), (0.0, 1.1, 0.0), (0.0, 0.8, -0.1)],
)
def test_is_improvement_rejects_bad_thresholds(threshold: float, min_ratio: float, drop: float) -> None:
    with pytest.raises(LoopError) as exc:
        is_improvement(
            ExecutionEvidence(0.5, 0.5, 0.5, 1, 1),
            ExecutionEvidence(0.6, 0.6, 0.6, 1, 1),
            threshold=threshold,
            min_valid_ratio=min_ratio,
            max_metric_drop=drop,
        )
    assert exc.value.code == HARNESS_EVAL_INVALID


def test_is_improvement_guards() -> None:
    before = ExecutionEvidence(0.8, 0.8, 0.8, 10, 10)
    assert not is_improvement(before, ExecutionEvidence(0.8, 0.8, 0.8, 10, 10))
    assert not is_improvement(before, ExecutionEvidence(0.9, 0.9, 0.81, 1, 10))
    assert not is_improvement(before, ExecutionEvidence(0.7, 0.9, 0.85, 10, 10))
    assert not is_improvement(before, ExecutionEvidence(0.9, 0.7, 0.85, 10, 10))
    assert is_improvement(before, ExecutionEvidence(0.9, 0.9, 0.9, 10, 10))
    zero_total = ExecutionEvidence(0.0, 0.0, 0.0, 0, 0)
    assert is_improvement(zero_total, ExecutionEvidence(0.1, 0.1, 0.1, 0, 0))
