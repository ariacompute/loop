"""Assemble the four-element envelope from a domain adjudication result (GC-05).

Plugins return a simple mapping (conclusion / reason / confidence / citation /
degraded). This component maps that into the platform envelope so every domain
shares one output contract, and routes low-confidence output through a gate.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..contracts.answer import AIAnswerEnvelope, Conclusion, EvidenceRef, ReasoningStep
from ..errors import GATE_REQUIRED, LoopError


def assemble_envelope(
    *,
    answer_id: str,
    result: Mapping[str, Any],
    generated_by: str = "plugin",
    created_at: str = "",
) -> AIAnswerEnvelope:
    """Build an envelope from a plugin result mapping.

    Accepted keys: ``text``/``conclusion``, ``severity``, ``category``,
    ``reason`` (or ``reasoning`` list), ``confidence``, ``citations`` (list of
    refs), ``generated``, ``degraded``. Missing evidence refs are tolerated but
    low-confidence/degraded answers are flagged for a human gate by the model.
    """
    conclusion_text = result.get("text") or result.get("conclusion")
    if not conclusion_text:
        raise LoopError(GATE_REQUIRED, "adjudication result has no conclusion text")

    reasoning = result.get("reasoning")
    if reasoning is None:
        reason = result.get("reason", "")
        reasoning = [reason] if reason else []
    if not isinstance(reasoning, (list, tuple)):
        raise LoopError(GATE_REQUIRED, "reasoning must be a list of claims")

    chain = tuple(
        ReasoningStep(step=index, claim=str(claim), source="plugin")
        for index, claim in enumerate(reasoning, start=1)
    )
    citations = result.get("citations", [])
    if not isinstance(citations, (list, tuple)):
        raise LoopError(GATE_REQUIRED, "citations must be a list of refs")
    evidence = tuple(
        EvidenceRef(ref=str(ref), source=result.get("evidence_source", "plugin"))
        for ref in citations
    )

    return AIAnswerEnvelope(
        answer_id=answer_id,
        conclusion=Conclusion(
            text=str(conclusion_text),
            severity=str(result.get("severity", "info")),
            category=str(result.get("category", "general")),
        ),
        reasoning_chain=chain,
        evidence=evidence,
        confidence=float(result.get("confidence", 0.0)),
        generated=bool(result.get("generated", True)),
        generated_by=str(result.get("generated_by", generated_by)),
        degraded=bool(result.get("degraded", False)),
        created_at=str(result.get("created_at", created_at)),
    )
