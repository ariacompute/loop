"""Tests for the customs sample plugin pack (P3, F0–F7 领域语义)."""

from __future__ import annotations

import asyncio

import pytest

from loop.a2a.cards import AgentSkill
from loop.agui.events import AguiEventAdapter
from loop.errors import PLUGIN_INVALID, LoopError
from loop.verticals import customs
from loop.verticals.customs import adapters, assets, duty, fault, graph, inspection, knowledge


def test_manifest_shipped_and_valid():
    manifest = customs.load_manifest()
    assert manifest.id == "customs-ops"
    assert "customs.fault-detect" in {s.id for s in manifest.skills}
    assert manifest.gates == ("before_dispatch", "before_report", "before_ingest")


def test_manifest_missing(monkeypatch):
    monkeypatch.setattr(customs, "MANIFEST_PATH", __import__("pathlib").Path("/nonexistent/x.json"))
    with pytest.raises(LoopError) as exc:
        customs.load_manifest()
    assert exc.value.code == PLUGIN_INVALID


def test_asset_kinds_and_validation():
    assert len(assets.KINDS) == 8
    assert assets.validate_kind("gpu") is True
    assert assets.validate_kind("unknown") is False
    assert assets.IMPORT_TEMPLATE == ("id", "kind", "name", "attributes")


def test_duty_roster():
    group = duty.DutyGroup("ops", ("alice", "bob", "carol"))
    assert group.oncall(0) == "alice"
    assert group.oncall(4) == "bob"
    assert duty.DutyGroup("empty", ()).oncall(0) == ""


def test_fault_rules():
    oom = fault.judge("GPU 显存 OOM 溢出")
    assert oom["severity"] == "high"
    assert oom["confidence"] >= 0.6
    net = fault.judge("网络丢包 latency")
    assert net["confidence"] < 0.6
    unknown = fault.judge("不知道什么问题")
    assert unknown["degraded"] is True


def test_inspection_rules():
    abnormal = inspection.judge("巡检发现 abnormal 告警")
    assert abnormal["result"]["cpu"] == "abnormal"
    normal = inspection.judge("常规巡检")
    assert normal["result"]["healthy"] is True
    assert inspection.TEMPLATE["ai_judge"] is True


def test_graph_rule():
    result = graph.judge("查看 depends_on 关系")
    assert result["relation"] == "depends_on"
    assert len(graph.RELATIONS) == 8
    assert len(graph.SCENARIOS) == 3
    assert graph.judge("无关")["relation"] == "affects"


def test_knowledge_templates():
    assert knowledge.missing_fields("incident", {"title": "t", "body": "b", "sources": ["s"]}) == ()
    assert "sources" in knowledge.missing_fields("incident", {"title": "t", "body": "b"})
    assert knowledge.missing_fields("unknown", {}) == ()


def test_adapters():
    ok = adapters.mock_payload("monitor", "hello")
    assert ok["provider"] == "mock" and ok["ok"] is True
    assert adapters.mock_payload("unknown", "x")["ok"] is False


def test_adjudicate_all_skill_paths():
    for skill in ("customs.fault-detect", "customs.inspection", "customs.graph"):
        answer = customs.adjudicate("显存 OOM abnormal depends_on", skill_id=skill)
        assert answer.generated_by == "plugin:customs-ops"
        assert answer.conclusion.text


def test_install(runtime):
    events: list = []

    async def emit(event):
        events.append(event)

    plugin_id = customs.install(runtime)
    assert plugin_id == "customs-ops"
    assert any(p.id == "customs-ops" for p in runtime.plugins.all())
    assert "gpu" in runtime.ledger.kinds
    customs.install(runtime)  # idempotent

    adapter = AguiEventAdapter(thread_id="t", run_id="r", emit=emit)
    skill = AgentSkill(id="customs.fault-detect", name="定界", plugin_of="customs-ops")
    result = asyncio.run(runtime.orchestrator.plugin_dispatch(skill, "GPU OOM", "token", adapter))
    assert result["result"]["ok"] is True
    assert any(getattr(e, "name", "") == "loop:envelope" for e in events)
