"""The four-element AI output contract (solution GA-01).

Every AI-generated result in the platform (fault localisation, knowledge Q&A,
inspection adjudication, assistant answers) is expressed as an
:class:`AIAnswerEnvelope`: conclusion / reasoning_chain / evidence / confidence,
plus provenance flags. The model is strict so malformed output fails at the
boundary rather than leaking into a report.

Hard rules encoded here:
- confidence below :data:`CONFIDENCE_GATE` forces a human gate;
- ``degraded=True`` forbids report finalisation;
- evidence refs must be回源 references (a short scheme prefix), never plaintext
  credentials.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..errors import ENVELOPE_INVALID, LoopError

SCHEMA_VERSION = "1.0"
CONFIDENCE_GATE = 0.6
MAX_REASONING_STEPS = 40
MAX_EVIDENCE = 40
MAX_TEXT = 2000

# 结论/推理链/证据/置信度 → 四个元素；generated/degraded 为来源与降级标识。


class Conclusion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    severity: str = "info"
    category: str = "general"

    @field_validator("text")
    @classmethod
    def _text_limit(cls, value: str) -> str:
        if not value or len(value) > MAX_TEXT:
            raise ValueError("conclusion.text must be 1..2000 chars")
        return value


class ReasoningStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: int
    claim: str
    source: str = ""

    @field_validator("claim")
    @classmethod
    def _claim_limit(cls, value: str) -> str:
        if len(value) > MAX_TEXT:
            raise ValueError("reasoning claim too long")
        return value


class EvidenceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: str
    snippet: str = ""
    source: str = ""

    @field_validator("ref")
    @classmethod
    def _ref_format(cls, value: str) -> str:
        if not value or len(value) > MAX_TEXT or ":" not in value:
            raise ValueError("evidence.ref must be a non-empty回源 reference with ':'")
        return value


class AIAnswerEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = SCHEMA_VERSION
    answer_id: str
    conclusion: Conclusion
    reasoning_chain: tuple[ReasoningStep, ...] = ()
    evidence: tuple[EvidenceRef, ...] = ()
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    generated: bool = True
    generated_by: str = "unknown"
    degraded: bool = False
    created_at: str = ""

    @field_validator("reasoning_chain")
    @classmethod
    def _chain_limit(cls, value: tuple[ReasoningStep, ...]) -> tuple[ReasoningStep, ...]:
        if len(value) > MAX_REASONING_STEPS:
            raise ValueError("reasoning_chain exceeds component budget")
        steps = [step.step for step in value]
        if steps != list(range(1, len(steps) + 1)):
            raise ValueError("reasoning_chain steps must be 1..N in order")
        return value

    @field_validator("evidence")
    @classmethod
    def _evidence_limit(cls, value: tuple[EvidenceRef, ...]) -> tuple[EvidenceRef, ...]:
        if len(value) > MAX_EVIDENCE:
            raise ValueError("evidence exceeds component budget")
        return value

    @model_validator(mode="after")
    def _schema_and_provenance(self) -> AIAnswerEnvelope:
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError("unsupported schema_version")
        if not self.answer_id:
            raise ValueError("answer_id must not be empty")
        if self.degraded and self.generated is False:
            raise ValueError("a degraded answer must be generated")
        return self

    def requires_gate(self) -> bool:
        """True when a human gate must block automatic dispatch/ingest/finalisation."""
        return self.confidence < CONFIDENCE_GATE or self.degraded

    def can_finalize(self) -> bool:
        """降级产出或低置信度结果禁止进入报告定稿/知识入库。"""
        return not self.requires_gate()

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def envelope_from_mapping(data: Mapping[str, Any]) -> AIAnswerEnvelope:
    """Validate a mapping into an envelope, mapping pydantic errors to LoopError.

    The error detail only carries the list of failing field locations, never the
    submitted values, so a rejected payload cannot leak secrets back to the
    caller or into an audit record.
    """
    try:
        return AIAnswerEnvelope.model_validate(dict(data))
    except Exception as exc:  # pydantic.ValidationError and TypeError both map here
        locations = []
        errors = getattr(exc, "errors", None)
        if callable(errors):
            for item in errors():
                locations.append(list(item.get("loc", ())))
        raise LoopError(
            ENVELOPE_INVALID,
            "AI answer envelope failed validation",
            400,
            {"fields": locations},
        ) from exc
