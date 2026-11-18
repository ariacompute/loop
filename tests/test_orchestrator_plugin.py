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
from loop.plugins.manifest import REQUIRED_GATES


def _card(skill_id="customs.fault-detect"):
    card = orchestrator_card()
    return card.model_copy(
        update={
            "skills": tuple(card.skills)
            + (AgentSkill(id=skill_id, name="定界", plugin_of="customs-ops"),)
        }
    )


def _events():
    emitted: list = []

    async def emit(event):
        emitted.append(event)

    return AguiEventAdapter(thread_id="t", run_id="r", emit=emit), emitted


def _orchestrator(tmp_path, card, resolver=None, dispatch=None):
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
    )


def test_plugin_skill_dispatch_emits_envelope(tmp_path):
    async def dispatch(skill, intent, token, events):
        return await dispatch_plugin(skill, intent, token, events)

    orch = _orchestrator(tmp_path, _card(), resolver=lambda intent: _card(), dispatch=dispatch)
    adapter, emitted = _events()
    result = asyncio.run(
        orch.handle(intent="请做 customs.fault-detect", token="t", peer_key="peer", events=adapter)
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
        orch.handle(intent="customs.fault-detect", token="t", peer_key="peer", events=adapter)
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


def test_resolve_card_uses_registry(runtime):
    runtime.plugins.register(
        {
            "id": "customs-ops",
            "display_name": "海关",
            "required_scopes": ["mcp:read"],
            "skills": [{"id": "customs.fault-detect", "required_scope": "mcp:read"}],
            "gates": list(REQUIRED_GATES),
        }
    )
    card = resolve_card(runtime)
    assert any(s.plugin_of == "customs-ops" for s in card.skills)
    runtime.plugins = None
    assert resolve_card(runtime) is runtime.orchestrator_card
