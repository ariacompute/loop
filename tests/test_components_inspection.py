"""Tests for inspection templates, snapshots, diff and anomaly events."""

from __future__ import annotations

import pytest

from loop.audit import AuditLog
from loop.components.inspection import InspectionService, InspectionTemplate
from loop.contracts.storage import InMemoryEventSource
from loop.errors import INSPECTION_INVALID, LoopError


def test_inspection_closed_loop(tmp_path):
    events = InMemoryEventSource()
    audit = AuditLog(str(tmp_path / "a.jsonl"))
    service = InspectionService(events=events, audit=audit)
    service.register(InspectionTemplate(id="t1", name="daily", items=("cpu", "mem")))
    first = service.run("t1", {"cpu": "ok", "mem": 60})
    assert first.diff == {}
    second = service.run("t1", {"cpu": "abnormal", "mem": 80})
    assert second.diff["cpu"] == {"from": "ok", "to": "abnormal"}
    assert len(service.snapshots("t1")) == 2
    assert events.recent()[0]["type"] == "inspection.anomaly"
    assert audit.recent(1)[0].action == "anomaly_to_event"
    assert service.templates()[0].id == "t1"
    assert second.to_dict()["template_id"] == "t1"


def test_inspection_identical_snapshot_has_no_diff():
    service = InspectionService()
    service.register(InspectionTemplate(id="t3", name="stable", items=("cpu",)))
    first = service.run("t3", {"cpu": 40})
    second = service.run("t3", {"cpu": 40})
    assert first.diff == {}
    assert second.diff == {}
    assert len(service.snapshots("t3")) == 2


def test_inspection_invalid_template_and_run():
    service = InspectionService()
    with pytest.raises(LoopError) as exc:
        service.register(InspectionTemplate(id="", name="x", items=()))
    assert exc.value.code == INSPECTION_INVALID
    with pytest.raises(LoopError):
        service.run("missing", {})


def test_inspection_bool_anomaly_and_no_sinks():
    service = InspectionService()
    service.register(InspectionTemplate(id="t2", name="svc", items=("healthy",)))
    report = service.run("t2", {"healthy": False})
    assert report.result["healthy"] is False
