"""Report generation and Word/PDF export, gated by the human闸口 (GC-09).

Export is only performed after the envelope can be finalised and the report gate
has been approved. Bytes are produced in-memory (no filesystem persistence).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..contracts.answer import AIAnswerEnvelope
from ..errors import REPORT_INVALID, LoopError


@dataclass
class Report:
    title: str
    answer: AIAnswerEnvelope
    body: str = ""
    sections: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "title": self.title,
            "body": self.body,
            "sections": list(self.sections),
            "answer": self.answer.to_dict(),
        }


def render_report(report: Report, fmt: str, *, gate_approved: bool) -> bytes:
    """Render a report to ``docx`` or ``pdf`` after gate approval.

    A degraded or low-confidence answer can never be finalised even if the
    caller claims the gate was approved.
    """
    if fmt not in {"docx", "pdf"}:
        raise LoopError(REPORT_INVALID, "unsupported report format")
    if not gate_approved:
        raise LoopError(REPORT_INVALID, "report gate not approved")
    if not report.answer.can_finalize():
        raise LoopError(REPORT_INVALID, "degraded or low-confidence answer cannot be finalised")

    lines = [report.title, *report.sections, report.body, report.answer.conclusion.text]
    if fmt == "docx":
        return _render_docx(lines)
    return _render_pdf(lines)


def _render_docx(lines: list[str]) -> bytes:
    from docx import Document

    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    from io import BytesIO

    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _render_pdf(lines: list[str]) -> bytes:
    from io import BytesIO

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    y = 800
    for line in lines:
        pdf.drawString(40, y, line[:90])
        y -= 20
        if y < 40:
            pdf.showPage()
            y = 800
    pdf.save()
    return buffer.getvalue()
