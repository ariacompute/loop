"""F5: incident/runbook/SOP/postmortem type 模板（领域语义）。"""

from __future__ import annotations

TYPES: tuple[str, ...] = ("incident", "runbook", "SOP", "postmortem")

REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "incident": ("title", "body", "sources"),
    "runbook": ("title", "body", "sources"),
    "SOP": ("title", "body"),
    "postmortem": ("title", "body", "sources"),
}


def missing_fields(doc_type: str, doc: dict) -> tuple[str, ...]:
    fields = REQUIRED_FIELDS.get(doc_type, ())
    return tuple(f for f in fields if not doc.get(f))
