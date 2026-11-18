"""Reusable platform components (P1 of the solution).

These are the flow/data skeletons shared by every vertical domain. They depend
only on contracts and the kernel, never on a specific plugin. Domain semantics
arrive as configuration or data, not as code here.
"""

from __future__ import annotations

from .workflow import (
    BEFORE_DISPATCH,
    BEFORE_INGEST,
    BEFORE_REPORT,
    GATES,
    GateResult,
    Workflow,
)
from .envelope import assemble_envelope
from .ledger import Asset, Ledger
from .report import Report, render_report
from .inspection import InspectionReport, InspectionTemplate, InspectionService
from .knowledge import KnowledgeLoop
from .graph import GraphQuery
from .rag import RagIndex
from .notify import NotifyHub

__all__ = [
    "BEFORE_DISPATCH",
    "BEFORE_INGEST",
    "BEFORE_REPORT",
    "GATES",
    "GateResult",
    "Workflow",
    "assemble_envelope",
    "Asset",
    "Ledger",
    "Report",
    "render_report",
    "InspectionReport",
    "InspectionTemplate",
    "InspectionService",
    "KnowledgeLoop",
    "GraphQuery",
    "RagIndex",
    "NotifyHub",
]
