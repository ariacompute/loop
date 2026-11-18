"""Tests for the envelope assembler and remaining components (batch A)."""

from __future__ import annotations

import pytest

from loop.components.envelope import assemble_envelope
from loop.errors import GATE_REQUIRED, LoopError


def test_assemble_envelope_with_all_fields():
    env = assemble_envelope(
        answer_id="a1",
        result={
            "text": "root cause",
            "severity": "high",
            "category": "resource",
            "reason": "util high",
            "confidence": 0.9,
            "citations": ["okf:/a.md", "artifact://task/1/x"],
        },
    )
    assert env.answer_id == "a1"
    assert env.conclusion.severity == "high"
    assert env.reasoning_chain[0].claim == "util high"
    assert len(env.evidence) == 2
    assert env.generated_by == "plugin"
    assert env.can_finalize() is True


def test_assemble_envelope_with_reasoning_list_and_defaults():
    env = assemble_envelope(
        answer_id="a2",
        result={
            "conclusion": "fallback text",
            "reasoning": ["step one", "step two"],
            "degraded": True,
            "generated": True,
        },
        generated_by="custom",
        created_at="2026-01-01",
    )
    assert [s.step for s in env.reasoning_chain] == [1, 2]
    assert env.generated_by == "custom"
    assert env.created_at == "2026-01-01"
    assert env.requires_gate() is True


def test_assemble_envelope_rejects_bad_inputs():
    with pytest.raises(LoopError) as exc:
        assemble_envelope(answer_id="a", result={})
    assert exc.value.code == GATE_REQUIRED
    with pytest.raises(LoopError):
        assemble_envelope(answer_id="a", result={"text": "x", "reasoning": "not a list"})
    with pytest.raises(LoopError):
        assemble_envelope(answer_id="a", result={"text": "x", "citations": "not a list"})
