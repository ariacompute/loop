"""Tests for the typed asset ledger."""

from __future__ import annotations

import pytest

from loop.audit import AuditLog
from loop.components.ledger import Asset, Ledger
from loop.errors import LEDGER_INVALID, LoopError


def _ledger(tmp_path=None):
    audit = AuditLog(str(tmp_path / "a.jsonl")) if tmp_path else None
    ledger = Ledger(kinds=("compute", "network"), audit=audit)
    return ledger, audit


def test_register_kind_and_crud(tmp_path):
    ledger, audit = _ledger(tmp_path)
    ledger.register_kind("storage")
    assert ledger.upsert(Asset(id="a1", kind="compute", name="GPU-1")) == "create"
    assert ledger.upsert(Asset(id="a1", kind="compute", name="GPU-2")) == "update"
    assert ledger.get("a1").name == "GPU-2"
    assert len(ledger.list("compute")) == 1
    assert len(ledger.list()) == 1
    assert ledger.remove("a1") is True
    assert ledger.remove("a1") is False
    assert len(ledger.changes()) == 3
    assert audit.recent(1)[0].action == "asset:delete"


def test_invalid_upsert():
    ledger, _ = _ledger()
    with pytest.raises(LoopError):
        ledger.register_kind("")
    with pytest.raises(LoopError):
        ledger.upsert(Asset(id="x", kind="unknown", name="x"))
    with pytest.raises(LoopError):
        ledger.upsert(Asset(id="", kind="compute", name="x"))
    with pytest.raises(LoopError):
        ledger.upsert(Asset(id="x", kind="compute", name=""))


def test_import_export_report():
    ledger, _ = _ledger()
    rows = [
        {"id": "a1", "kind": "compute", "name": "gpu"},
        {"id": "", "kind": "compute", "name": "bad"},
        {"id": "a2", "kind": "network", "name": "switch"},
    ]
    report = ledger.import_rows(rows)
    assert report == {
        "total": 3,
        "imported": 2,
        "errors": [{"row": 2, "code": LEDGER_INVALID, "message": "asset requires id and name"}],
    }
    exported = ledger.export_rows()
    assert exported[0]["id"] == "a1"
    assert "attributes" in exported[0]


def test_asset_to_dict():
    asset = Asset(id="a", kind="compute", name="n", attributes={"x": 1})
    dumped = asset.to_dict()
    dumped["attributes"]["y"] = 2
    assert "y" not in asset.attributes
