"""Inspection templates, scheduling, snapshots, comparison and异常转事件 (GC-12)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..audit import AuditLog
from ..contracts.storage import EventSource
from ..errors import INSPECTION_INVALID, LoopError


@dataclass(frozen=True)
class InspectionTemplate:
    id: str
    name: str
    items: tuple[str, ...]
    cron: str = "0 2 * * *"
    ai_judge: bool = False


@dataclass
class InspectionReport:
    template_id: str
    result: dict[str, Any]
    diff: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"template_id": self.template_id, "result": self.result, "diff": self.diff}


class InspectionService:
    """Holds templates + snapshots and produces comparison reports."""

    def __init__(
        self,
        *,
        events: EventSource | None = None,
        audit: AuditLog | None = None,
    ) -> None:
        self.events = events
        self.audit = audit
        self._templates: dict[str, InspectionTemplate] = {}
        self._snapshots: dict[str, list[dict[str, Any]]] = {}

    def register(self, template: InspectionTemplate) -> None:
        if not template.id or not template.items:
            raise LoopError(INSPECTION_INVALID, "inspection template requires id and items")
        self._templates[template.id] = template
        self._snapshots.setdefault(template.id, [])

    def run(self, template_id: str, result: dict[str, Any]) -> InspectionReport:
        template = self._templates.get(template_id)
        if template is None:
            raise LoopError(INSPECTION_INVALID, f"unknown inspection template {template_id}")
        snapshots = self._snapshots[template_id]
        diff = _diff(snapshots[-1], result) if snapshots else {}
        snapshots.append(dict(result))
        report = InspectionReport(template_id=template_id, result=dict(result), diff=diff)

        anomalies = [k for k, v in result.items() if v == "abnormal" or v is False]
        for name in anomalies:
            event = {"type": "inspection.anomaly", "template": template_id, "item": name}
            if self.events is not None:
                self.events.publish(event)
            if self.audit is not None:
                self.audit.record(
                    layer="inspection",
                    action="anomaly_to_event",
                    decision="allow",
                    subject=template_id,
                    reason_code="OK",
                    detail={"item": name},
                )
        return report

    def snapshots(self, template_id: str) -> tuple[dict[str, Any], ...]:
        return tuple(self._snapshots.get(template_id, []))

    def templates(self) -> tuple[InspectionTemplate, ...]:
        return tuple(self._templates.values())


def _diff(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    changed: dict[str, Any] = {}
    for key in set(previous) | set(current):
        if previous.get(key) != current.get(key):
            changed[key] = {"from": previous.get(key), "to": current.get(key)}
    return changed
