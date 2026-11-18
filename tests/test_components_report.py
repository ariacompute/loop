"""Tests for report rendering and gating."""

from __future__ import annotations

import pytest

from loop.components.envelope import assemble_envelope
from loop.components.report import Report, render_report
from loop.errors import REPORT_INVALID, LoopError


def _report(degraded=False):
    answer = assemble_envelope(
        answer_id="a1",
        result={"text": "conclusion text", "confidence": 0.9, "degraded": degraded},
    )
    return Report(title="Incident Report", answer=answer, body="Details", sections=["Overview"])


@pytest.mark.parametrize("fmt,magic", [("docx", b"PK"), ("pdf", b"%PDF")])
def test_render_report_success(fmt, magic):
    data = render_report(_report(), fmt, gate_approved=True)
    assert data.startswith(magic)
    assert len(data) > 100


def test_render_report_gate_and_degradation():
    with pytest.raises(LoopError) as exc:
        render_report(_report(), "docx", gate_approved=False)
    assert exc.value.code == REPORT_INVALID
    with pytest.raises(LoopError):
        render_report(_report(degraded=True), "pdf", gate_approved=True)


def test_render_report_rejects_unknown_format():
    with pytest.raises(LoopError):
        render_report(_report(), "html", gate_approved=True)


def test_pdf_pagination():
    report = _report()
    report.sections = [f"section {i}" for i in range(60)]
    data = render_report(report, "pdf", gate_approved=True)
    assert data.count(b"/Type /Page") >= 2


def test_report_to_dict():
    data = _report().to_dict()
    assert data["title"] == "Incident Report"
    assert data["answer"]["answer_id"] == "a1"
