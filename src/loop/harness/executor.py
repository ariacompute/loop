"""Executor SPI, deterministic offline executor and evidence-based evaluator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from ..audit import fingerprint
from ..errors import HARNESS_EVAL_INVALID, LoopError
from .components import Harness

PARSE_GUARD = "PARSE_GUARD"


@dataclass(frozen=True)
class Sample:
    """One labelled task item; ``expected`` is the human label."""

    id: str
    expected: str
    context: str = ""

    def to_dict(self) -> dict[str, object]:
        return {"id": self.id, "expected": self.expected, "context": self.context}


@dataclass(frozen=True)
class Task:
    task_id: str
    samples: tuple[Sample, ...]
    category: str = "general"

    def to_dict(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "category": self.category,
            "samples": [sample.to_dict() for sample in self.samples],
        }


@dataclass(frozen=True)
class Prediction:
    id: str
    predicted: str
    reasoning: str = ""
    parseable: bool = True


@dataclass(frozen=True)
class Disagreement:
    sample_id: str
    expected: str
    predicted: str
    reasoning: str
    kind: str

    def to_dict(self) -> dict[str, object]:
        return {
            "sample_id": self.sample_id,
            "expected": self.expected,
            "predicted": self.predicted,
            "reasoning": self.reasoning,
            "kind": self.kind,
        }


@dataclass(frozen=True)
class ExecutionEvidence:
    """Comparable execution result: aggregate metrics plus disagreement detail."""

    precision: float
    recall: float
    f1: float
    valid_samples: int
    total_samples: int
    disagreements: tuple[Disagreement, ...] = ()
    trace: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
            "valid_samples": self.valid_samples,
            "total_samples": self.total_samples,
            "disagreements": [item.to_dict() for item in self.disagreements],
            "trace": list(self.trace),
        }


@runtime_checkable
class Executor(Protocol):
    async def run(self, task: Task, harness: Harness) -> ExecutionEvidence: ...


class MockExecutor:
    """Hash-driven executor: deterministic, offline and sensitive to harness content."""

    def __init__(self, *, bias: str | None = None) -> None:
        self.bias = bias

    async def run(self, task: Task, harness: Harness) -> ExecutionEvidence:
        bias_value = int(fingerprint(self.bias or harness.digest()), 16)
        predictions: list[Prediction] = []
        for sample in task.samples:
            token = int(fingerprint(f"{sample.id}:{sample.context}"), 16)
            predicted = "problem" if ((token + bias_value) % 10) < 5 else "normal"
            guarded = PARSE_GUARD in harness.components["systemprompt"]
            parseable = not ("unparseable" in sample.context and not guarded)
            reasoning = f"rule:{bias_value % 7};sample:{token % 7}"
            predictions.append(
                Prediction(id=sample.id, predicted=predicted, reasoning=reasoning, parseable=parseable)
            )
        return evaluate(task, predictions)


def evaluate(task: Task, predictions: tuple[Prediction, ...] | list[Prediction]) -> ExecutionEvidence:
    """Compute precision/recall/F1 for the ``problem`` class and list all disagreements."""
    by_id = {item.id: item for item in predictions}
    tp = fp = fn = valid = 0
    disagreements: list[Disagreement] = []
    for sample in task.samples:
        prediction = by_id.get(sample.id)
        if prediction is None or not prediction.parseable:
            disagreements.append(
                Disagreement(
                    sample_id=sample.id,
                    expected=sample.expected,
                    predicted="" if prediction is None else prediction.predicted,
                    reasoning="" if prediction is None else prediction.reasoning,
                    kind="format",
                )
            )
            continue
        valid += 1
        if prediction.predicted == "problem":
            if sample.expected == "problem":
                tp += 1
            else:
                fp += 1
                disagreements.append(
                    Disagreement(
                        sample_id=sample.id,
                        expected=sample.expected,
                        predicted=prediction.predicted,
                        reasoning=prediction.reasoning,
                        kind="false_positive",
                    )
                )
        elif sample.expected == "problem":
            fn += 1
            disagreements.append(
                Disagreement(
                    sample_id=sample.id,
                    expected=sample.expected,
                    predicted=prediction.predicted,
                    reasoning=prediction.reasoning,
                    kind="miss",
                )
            )
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return ExecutionEvidence(
        precision=precision,
        recall=recall,
        f1=f1,
        valid_samples=valid,
        total_samples=len(task.samples),
        disagreements=tuple(disagreements),
        trace=(f"tp:{tp}", f"fp:{fp}", f"fn:{fn}"),
    )


def is_improvement(
    before: ExecutionEvidence,
    after: ExecutionEvidence,
    *,
    threshold: float = 0.01,
    min_valid_ratio: float = 0.8,
    max_metric_drop: float = 0.05,
) -> bool:
    """Adopt only on a clear primary-metric gain with no hidden regression."""
    if threshold < 0 or not 0 <= min_valid_ratio <= 1 or max_metric_drop < 0:
        raise LoopError(HARNESS_EVAL_INVALID, "invalid evaluation thresholds")
    if after.f1 - before.f1 <= threshold:
        return False
    if after.total_samples and after.valid_samples / after.total_samples < min_valid_ratio:
        return False
    if after.precision + max_metric_drop < before.precision:
        return False
    if after.recall + max_metric_drop < before.recall:
        return False
    return True
