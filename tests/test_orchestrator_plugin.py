"""Tests for plugin skill routing through the orchestrator."""

from __future__ import annotations

import asyncio

import pytest

from loop.a2a.cards import AgentSkill, orchestrator_card
from loop.a2a.orchestrator import Orchestrator
from loop.a2a.specialist import SpecialistAgent, SpecialistResult
from loop.agui.events import AguiEventAdapter
from loop.app_platform import dispatch_plugin, resolve_card
from loop.audit import AuditLog
from loop.components.workflow import (
    BEFORE_DISPATCH,
    BEFORE_INGEST,
    BEFORE_REPORT,
    Workflow,
)
from loop.errors import GATE_REQUIRED, LoopError
from loop.gates import GateDecisionStore
from loop.plugins.manifest import REQUIRED_GATES


def _card(skill_id="ops.fault-detect"):
    card = orchestrator_card()
    return card.model_copy(
        update={
            "skills": tuple(card.skills)
            + (AgentSkill(id=skill_id, name="定界", plugin_of="ext-integrations"),)
        }
    )


def _events():
    emitted: list = []

    async def emit(event):
        emitted.append(event)

    return AguiEventAdapter(thread_id="t", run_id="r", emit=emit), emitted


class _ApprovingGates(GateDecisionStore):
    async def wait(self, task_id, gate, subject):
        return self.decide(task_id, gate, subject, True)


def _orchestrator(tmp_path, card, resolver=None, dispatch=None, gates=None):
    backup = SpecialistAgent(
        orchestrator_card(),
        mcp_url="http://127.0.0.1:1/mcp",
        peer_key="peer",
    )
    return Orchestrator(
        card=card,
        specialist=backup,
        specialist_card=card,
        audit=AuditLog(str(tmp_path / "audit.jsonl")),
        skill_resolver=resolver,
        plugin_dispatch=dispatch,
        gate_store=gates if gates is not None else _ApprovingGates(),
        answer_sink=lambda answer: None,
    )


def test_plugin_skill_dispatch_emits_envelope(tmp_path):
    async def dispatch(skill, intent, token, events):
        return await dispatch_plugin(skill, intent, token, events)

    orch = _orchestrator(tmp_path, _card(), resolver=lambda intent: _card(), dispatch=dispatch)
    adapter, emitted = _events()
    result = asyncio.run(
        orch.handle(
            intent="请做 ops.fault-detect",
            token="t",
            peer_key="peer",
            events=adapter,
            task_id="run-1",
            subject="alice",
        )
    )
    assert result["ok"] is True
    assert orch.envelopes
    assert any(getattr(e, "name", "") == "loop:envelope" for e in emitted)
    assert any(
        getattr(e, "value", {}).get("messages", [{}])[0].get("createSurface", {}).get("surfaceId") == "answer"
        for e in emitted
        if getattr(e, "name", "") == "loop:a2ui"
    )


def test_plugin_dispatch_with_explicit_result(tmp_path):
    async def dispatch(skill, intent, token, events):
        return {"result": SpecialistResult(ok=True, tool="plugin:x", payload={})}

    orch = _orchestrator(tmp_path, _card(), resolver=lambda intent: _card(), dispatch=dispatch)
    adapter, _ = _events()
    result = asyncio.run(
        orch.handle(intent="ops.fault-detect", token="t", peer_key="peer", events=adapter)
    )
    assert result["ok"] is True
    assert orch.envelopes == {}


def test_no_plugin_hooks_uses_legacy_path(tmp_path, monkeypatch):
    async def fake_run(self, skill, intent, token):
        return SpecialistResult(ok=True, tool="loop.read_metrics", payload={"a2uiMessages": []})

    monkeypatch.setattr(SpecialistAgent, "run", fake_run)
    orch = _orchestrator(tmp_path, orchestrator_card())
    adapter, _ = _events()
    result = asyncio.run(
        orch.handle(intent="collect metrics", token="t", peer_key="peer", events=adapter)
    )
    assert result["ok"] is True


def test_low_confidence_plugin_denied_without_human_approval(tmp_path):
    class _DenyingGates(GateDecisionStore):
        async def wait(self, task_id, gate, subject):
            return False

    async def dispatch(skill, intent, token, events):
        return await dispatch_plugin(skill, intent, token, events)

    orch = _orchestrator(
        tmp_path,
        _card(),
        resolver=lambda intent: _card(),
        dispatch=dispatch,
        gates=_DenyingGates(),
    )
    adapter, emitted = _events()
    result = asyncio.run(
        orch.handle(
            intent="请做 ops.fault-detect",
            token="t",
            peer_key="peer",
            events=adapter,
            task_id="deny-1",
            subject="alice",
        )
    )
    assert result["ok"] is False
    assert result["reason_code"] == "GATE_REQUIRED"
    assert orch.envelopes == {}
    gate_events = [
        event.value
        for event in emitted
        if getattr(event, "name", "") == "loop:gate"
    ]
    assert any(item["reason_code"] == "GATE_PENDING" for item in gate_events)
    assert any(
        record.action == "gate:before_dispatch"
        and record.reason_code == "GATE_REQUIRED"
        for record in orch.audit.recent()
    )


def test_invalid_plugin_result_fails_closed(tmp_path) -> None:
    async def dispatch(skill, intent, token, events):
        return {"result": "not-a-structured-result"}

    orch = _orchestrator(
        tmp_path, _card(), resolver=lambda intent: _card(), dispatch=dispatch
    )
    adapter, _ = _events()
    with pytest.raises(LoopError) as exc:
        asyncio.run(
            orch.handle(
                intent="ops.fault-detect",
                token="t",
                peer_key="peer",
                events=adapter,
                task_id="bad-result",
                subject="alice",
            )
        )
    assert exc.value.code == "PLUGIN_RESULT_INVALID"
    assert orch.envelopes == {}


def test_impure_plugin_dispatch_is_rejected(tmp_path) -> None:
    holder: dict[str, object] = {}

    async def dispatch(skill, intent, token, events):
        target = holder["orch"]
        target.envelopes["leaked"] = object()  # type: ignore[attr-defined]
        return {"result": {"ok": True, "tool": "plugin:x", "payload": {}}}

    orch = _orchestrator(
        tmp_path, _card(), resolver=lambda intent: _card(), dispatch=dispatch
    )
    holder["orch"] = orch
    adapter, _ = _events()
    with pytest.raises(LoopError) as exc:
        asyncio.run(
            orch.handle(
                intent="ops.fault-detect",
                token="t",
                peer_key="peer",
                events=adapter,
                task_id="impure",
                subject="alice",
            )
        )
    assert exc.value.code == "PLUGIN_RESULT_INVALID"
    assert orch.envelopes == {}


def test_plugin_dispatch_cannot_publish_answers(tmp_path) -> None:
    holder: dict[str, object] = {}

    async def dispatch(skill, intent, token, events):
        holder["orch"].answer_sink(None)  # type: ignore[attr-defined]
        return {"result": {"ok": True, "tool": "plugin:x", "payload": {}}}

    orch = _orchestrator(
        tmp_path, _card(), resolver=lambda intent: _card(), dispatch=dispatch
    )
    holder["orch"] = orch
    adapter, _ = _events()
    with pytest.raises(LoopError) as exc:
        asyncio.run(
            orch.handle(
                intent="ops.fault-detect",
                token="t",
                peer_key="peer",
                events=adapter,
                task_id="sink",
                subject="alice",
            )
        )
    assert exc.value.code == "PLUGIN_RESULT_INVALID"


def test_gate_pending_is_published_after_registration(tmp_path, monkeypatch) -> None:
    order: list[str] = []

    class RecordingGates(_ApprovingGates):
        def request(self, task_id, gate, subject):
            order.append("request")
            super().request(task_id, gate, subject)

    original = AguiEventAdapter.gate

    async def tracked(self, gate_name, *, passed, reason_code="OK", task_id=""):
        if reason_code == "GATE_PENDING":
            order.append("event")
        await original(self, gate_name, passed=passed, reason_code=reason_code, task_id=task_id)

    monkeypatch.setattr(AguiEventAdapter, "gate", tracked)

    async def dispatch(skill, intent, token, events):
        return await dispatch_plugin(skill, intent, token, events)

    orch = _orchestrator(
        tmp_path,
        _card(),
        resolver=lambda intent: _card(),
        dispatch=dispatch,
        gates=RecordingGates(),
    )
    adapter, _ = _events()
    result = asyncio.run(
        orch.handle(
            intent="ops.fault-detect",
            token="t",
            peer_key="peer",
            events=adapter,
            task_id="order-1",
            subject="alice",
        )
    )
    assert result["ok"] is True
    assert order[:2] == ["request", "event"]


def test_handle_denies_skill_when_caller_scopes_are_insufficient(tmp_path):
    async def dispatch(skill, intent, token, events):
        raise AssertionError("dispatch must not run without the required scope")

    orch = _orchestrator(
        tmp_path, _card(), resolver=lambda intent: _card(), dispatch=dispatch
    )
    adapter, _ = _events()
    result = asyncio.run(
        orch.handle(
            intent="请做 ops.fault-detect",
            token="t",
            peer_key="peer",
            events=adapter,
            task_id="scope-deny",
            subject="alice",
            scopes=(),
        )
    )
    assert result["reason_code"] == "CAPABILITY_DENIED"


def test_envelope_normalization_and_missing_task_id(tmp_path):
    orch = _orchestrator(
        tmp_path,
        _card(),
        resolver=lambda intent: _card(),
        dispatch=lambda skill, intent, token, events: dispatch_plugin(skill, intent, token, events),
    )
    adapter, _ = _events()
    result = asyncio.run(
        orch.handle(
            intent="请做 ops.fault-detect", token="t", peer_key="peer", events=adapter
        )
    )
    assert result["reason_code"] == GATE_REQUIRED

    answer = asyncio.run(
        dispatch_plugin(AgentSkill(id="ops.fault-detect", name="x"), "x", "t", adapter)
    )["envelope"]
    assert orch._as_envelope(answer.to_dict()).answer_id == answer.answer_id
    assert orch._as_envelope(object()) is None


def test_plugin_success_without_answer_sink(tmp_path):
    orch = _orchestrator(
        tmp_path,
        _card(),
        resolver=lambda intent: _card(),
        dispatch=lambda skill, intent, token, events: dispatch_plugin(skill, intent, token, events),
    )
    orch.answer_sink = None
    adapter, _ = _events()
    result = asyncio.run(
        orch.handle(
            intent="请做 ops.fault-detect",
            token="t",
            peer_key="peer",
            events=adapter,
            task_id="run-sink",
            subject="alice",
        )
    )
    assert result["ok"] is True
    assert orch.envelopes


def test_gate_helper_reraises_unrelated_error(tmp_path, monkeypatch):
    orch = _orchestrator(tmp_path, _card())

    def boom(*args, **kwargs):
        raise LoopError("CAPABILITY_DENIED", "unexpected", 400)

    monkeypatch.setattr(Workflow, "evaluate_gate", boom)
    adapter, emitted = _events()
    workflow = Workflow(task_id="x", audit=orch.audit)
    workflow.start()
    with pytest.raises(LoopError) as exc:
        asyncio.run(
            orch._evaluate_gate(
                workflow, BEFORE_DISPATCH, None, adapter, task_id="x", subject="alice"
            )
        )
    assert exc.value.code == "CAPABILITY_DENIED"
    assert not any(getattr(event, "name", "") == "loop:gate" for event in emitted)


@pytest.mark.parametrize("gate", [BEFORE_DISPATCH, BEFORE_INGEST, BEFORE_REPORT])
def test_specialist_gate_failure_paths(tmp_path, monkeypatch, gate):
    original = Workflow.evaluate_gate

    def patched(self, actual_gate, *args, **kwargs):
        if actual_gate == gate:
            raise LoopError(GATE_REQUIRED, "gate failed", 400)
        return original(self, actual_gate, *args, **kwargs)

    monkeypatch.setattr(Workflow, "evaluate_gate", patched)
    orch = _orchestrator(
        tmp_path, orchestrator_card(), resolver=lambda intent: orchestrator_card()
    )

    async def successful_run(skill, intent, token):
        return SpecialistResult(
            ok=True, tool="loop.read_metrics", payload={"metrics": []}, reason_code="OK"
        )

    orch.specialist.run = successful_run
    adapter, _ = _events()
    result = asyncio.run(
        orch.handle(
            intent="collect metrics",
            token="t",
            peer_key="peer",
            events=adapter,
            task_id="run-g",
            subject="alice",
        )
    )
    assert result["ok"] is False
    assert result["reason_code"] == GATE_REQUIRED


def test_plugin_report_gate_failure_path(tmp_path, monkeypatch):
    original = Workflow.evaluate_gate

    def patched(self, actual_gate, *args, **kwargs):
        if actual_gate == BEFORE_REPORT:
            raise LoopError(GATE_REQUIRED, "report gate failed", 400)
        return original(self, actual_gate, *args, **kwargs)

    monkeypatch.setattr(Workflow, "evaluate_gate", patched)

    async def dispatch(skill, intent, token, events):
        return await dispatch_plugin(skill, intent, token, events)

    stored: list = []
    orch = _orchestrator(
        tmp_path, _card(), resolver=lambda intent: _card(), dispatch=dispatch
    )
    orch.answer_sink = stored.append
    adapter, emitted = _events()
    result = asyncio.run(
        orch.handle(
            intent="请做 ops.fault-detect",
            token="t",
            peer_key="peer",
            events=adapter,
            task_id="run-r",
            subject="alice",
        )
    )
    assert result["reason_code"] == GATE_REQUIRED
    assert not any(getattr(event, "name", "") == "loop:envelope" for event in emitted)
    assert stored == [] and orch.envelopes == {}


def test_resolve_card_uses_registry(runtime):
    runtime.plugins.register(
        {
            "id": "ext-integrations",
            "display_name": "外部系统",
            "required_scopes": ["mcp:read"],
            "skills": [{"id": "ops.fault-detect", "required_scope": "mcp:read"}],
            "gates": list(REQUIRED_GATES),
        }
    )
    card = resolve_card(runtime)
    assert any(s.plugin_of == "ext-integrations" for s in card.skills)
    runtime.plugins = None
    assert resolve_card(runtime) is runtime.orchestrator_card
