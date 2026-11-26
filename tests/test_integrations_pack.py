"""Tests for the external-systems integration sample plugin pack."""

from __future__ import annotations

import asyncio

import pytest

from loop.a2a.cards import AgentSkill
from loop.agui.events import AguiEventAdapter
from loop.errors import PLUGIN_INVALID, LoopError
from loop.verticals import integrations
from loop.verticals.integrations import adapters, assets, duty, fault, graph, inspection, knowledge


def test_manifest_shipped_and_valid():
    manifest = integrations.load_manifest()
    assert manifest.id == "ext-integrations"
    assert "ops.fault-detect" in {s.id for s in manifest.skills}
    assert manifest.gates == ("before_dispatch", "before_report", "before_ingest")


def test_manifest_missing(monkeypatch):
    monkeypatch.setattr(integrations, "MANIFEST_PATH", __import__("pathlib").Path("/nonexistent/x.json"))
    with pytest.raises(LoopError) as exc:
        integrations.load_manifest()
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
    for skill in ("ops.fault-detect", "ops.inspection", "ops.graph"):
        answer = integrations.adjudicate("显存 OOM abnormal depends_on", skill_id=skill)
        assert answer.generated_by == "plugin:ext-integrations"
        assert answer.conclusion.text


def test_install_without_optional_runtime_parts():
    class _EmptyRuntime:
        plugins = None
        ledger = None
        answers = None
        orchestrator = None

    runtime = _EmptyRuntime()
    assert integrations.install(runtime) == "ext-integrations"
    assert runtime.orchestrator is None


async def test_install_dispatch_without_answer_registry():
    class _Orchestrator:
        pass

    class _Runtime:
        plugins = None
        ledger = None
        answers = None
        orchestrator = _Orchestrator()

    runtime = _Runtime()
    integrations.install(runtime)
    events: list = []

    async def emit(event):
        events.append(event)

    adapter = AguiEventAdapter(thread_id="t", run_id="r", emit=emit)
    skill = AgentSkill(id="ops.fault-detect", name="定界", plugin_of="ext-integrations")
    result = await runtime.orchestrator.plugin_dispatch(skill, "network jitter", "token", adapter)
    assert result["result"]["ok"] is True
    assert result["envelope"].requires_gate() is True
    assert events == []


def test_handle_with_integrations_dispatch_does_not_crash(runtime):
    from loop.gates import GateDecisionStore

    class _Approving(GateDecisionStore):
        async def wait(self, task_id, gate, subject):
            return self.decide(task_id, gate, subject, True)

    integrations.install(runtime)
    runtime.orchestrator.gate_store = _Approving()
    stored: list = []
    runtime.orchestrator.answer_sink = stored.append
    emitted: list = []

    async def emit(event):
        emitted.append(event)

    adapter = AguiEventAdapter(thread_id="t", run_id="r", emit=emit)
    result = asyncio.run(
        runtime.orchestrator.handle(
            intent="run ops.fault-detect",
            token="t",
            peer_key="peer-loop-agent-dev",
            events=adapter,
            task_id="integration-run",
            subject="alice",
        )
    )
    assert result["ok"] is True
    assert len(stored) == 1
    assert stored[0].answer_id in runtime.orchestrator.envelopes
    assert any(getattr(e, "name", "") == "loop:envelope" for e in emitted)


def test_install(runtime):
    events: list = []

    async def emit(event):
        events.append(event)

    plugin_id = integrations.install(runtime)
    assert plugin_id == "ext-integrations"
    assert any(p.id == "ext-integrations" for p in runtime.plugins.all())
    assert "gpu" in runtime.ledger.kinds
    integrations.install(runtime)  # idempotent

    adapter = AguiEventAdapter(thread_id="t", run_id="r", emit=emit)
    skill = AgentSkill(id="ops.fault-detect", name="定界", plugin_of="ext-integrations")
    result = asyncio.run(runtime.orchestrator.plugin_dispatch(skill, "network jitter", "token", adapter))
    assert result["result"]["ok"] is True
    assert result["envelope"].requires_gate() is True
    assert events == []
