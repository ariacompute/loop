"""Tests for the four-element AI answer contract (GA-01)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from loop.contracts.answer import (
    CONFIDENCE_GATE,
    AIAnswerEnvelope,
    Conclusion,
    EvidenceRef,
    ReasoningStep,
    envelope_from_mapping,
)
from loop.errors import ENVELOPE_INVALID, LoopError


def _envelope(**overrides):
    data = {
        "answer_id": "ans-1",
        "conclusion": {"text": "root cause", "severity": "high", "category": "resource"},
        "reasoning_chain": [
            {"step": 1, "claim": "util 98%", "source": "INT-02#m"},
            {"step": 2, "claim": "OOM log", "source": "INT-02#log"},
        ],
        "evidence": [{"ref": "okf:/incident.md", "snippet": "...", "source": "mem"}],
        "confidence": 0.86,
        "generated": True,
        "generated_by": "model:x",
        "degraded": False,
        "created_at": "2026-11-18T08:00:00Z",
    }
    data.update(overrides)
    return AIAnswerEnvelope.model_validate(data)


def test_envelope_happy_path():
    env = _envelope()
    assert env.schema_version == "1.0"
    assert env.requires_gate() is False
    assert env.can_finalize() is True
    dumped = env.to_dict()
    assert dumped["conclusion"]["text"] == "root cause"
    assert dumped["reasoning_chain"][0]["step"] == 1


def test_low_confidence_and_degraded_force_gate():
    low = _envelope(confidence=CONFIDENCE_GATE - 0.01)
    assert low.requires_gate() is True
    assert low.can_finalize() is False
    degraded = _envelope(degraded=True)
    assert degraded.requires_gate() is True
    assert degraded.can_finalize() is False


def test_defaults_and_empty_collections():
    env = AIAnswerEnvelope(answer_id="a", conclusion=Conclusion(text="x"))
    assert env.confidence == 0.0
    assert env.generated is True
    assert env.generated_by == "unknown"
    assert env.reasoning_chain == ()
    assert env.evidence == ()
    assert env.created_at == ""


def test_conclusion_text_limit():
    with pytest.raises(ValidationError):
        Conclusion(text="")
    with pytest.raises(ValidationError):
        Conclusion(text="x" * 2001)


def test_reasoning_claim_limit():
    with pytest.raises(ValidationError):
        ReasoningStep(step=1, claim="x" * 2001)


def test_evidence_ref_format():
    with pytest.raises(ValidationError):
        EvidenceRef(ref="")
    with pytest.raises(ValidationError):
        EvidenceRef(ref="no-colon")


def test_chain_limit_and_ordering():
    steps = [{"step": i + 1, "claim": "c", "source": ""} for i in range(41)]
    with pytest.raises(ValidationError):
        _envelope(reasoning_chain=steps)
    with pytest.raises(ValidationError):
        _envelope(reasoning_chain=[{"step": 2, "claim": "c"}])


def test_evidence_limit():
    refs = [{"ref": f"okf:/e{i}.md"} for i in range(41)]
    with pytest.raises(ValidationError):
        _envelope(evidence=refs)


def test_schema_and_provenance_validation():
    with pytest.raises(ValidationError):
        _envelope(schema_version="0.9")
    with pytest.raises(ValidationError):
        _envelope(answer_id="")
    with pytest.raises(ValidationError):
        _envelope(degraded=True, generated=False)


def test_confidence_bounds():
    with pytest.raises(ValidationError):
        _envelope(confidence=-0.1)
    with pytest.raises(ValidationError):
        _envelope(confidence=1.1)


def test_extra_keys_forbidden():
    with pytest.raises(ValidationError):
        AIAnswerEnvelope(answer_id="a", conclusion=Conclusion(text="x"), surprise=1)


def test_envelope_from_mapping_success():
    env = envelope_from_mapping(
        {
            "answer_id": "a2",
            "conclusion": {"text": "ok"},
            "confidence": 0.9,
        }
    )
    assert env.answer_id == "a2"


def test_envelope_from_mapping_without_validation_errors():
    with pytest.raises(LoopError) as exc:
        envelope_from_mapping(None)
    assert exc.value.code == ENVELOPE_INVALID
    assert exc.value.detail["fields"] == []


def test_envelope_from_mapping_failure_is_redacted():
    with pytest.raises(LoopError) as exc:
        envelope_from_mapping(
            {"answer_id": "a", "conclusion": {"text": ""}, "generated_by": "SECRET_TOKEN_VALUE"}
        )
    assert exc.value.code == ENVELOPE_INVALID
    assert "text" in str(exc.value.detail["fields"])
    assert "SECRET_TOKEN_VALUE" not in str(exc.value.detail)
