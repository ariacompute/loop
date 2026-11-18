"""Tests for plugin registration, discovery, skill merging and unloading."""

from __future__ import annotations

import pytest

from loop.a2a.cards import AgentCard, choose_skill
from loop.audit import AuditLog
from loop.errors import PLUGIN_NOT_FOUND, PLUGIN_UNLOADED, LoopError
from loop.plugins.manifest import REQUIRED_GATES
from loop.plugins.registry import PluginRegistry


def _data(plugin_id="customs-ops", skill_id="customs.fault-detect"):
    return {
        "id": plugin_id,
        "version": "0.1.0",
        "display_name": "海关",
        "required_scopes": ["mcp:read"],
        "skills": [{"id": skill_id, "required_scope": "mcp:read", "entry": "fault/detect.py"}],
        "gates": list(REQUIRED_GATES),
    }


def _base_card():
    return AgentCard(
        name="loop-orchestrator",
        description="d",
        endpoint="loop://orchestrator",
        skills=(__import__("loop.a2a.cards", fromlist=["AgentSkill"]).AgentSkill(id="read_metrics", name="read"),),
    )


def test_register_discover_merge_and_route(tmp_path):
    registry = PluginRegistry(audit=AuditLog(str(tmp_path / "a.jsonl")))
    plugin = registry.register(_data())
    assert plugin.id == "customs-ops"
    assert plugin.skills()[0].plugin_of == "customs-ops"

    discovered = registry.discover()
    assert len(discovered) == 1
    assert discovered[0].lifecycle.state == "discovered"

    merged = registry.merge_card(_base_card())
    assert len(merged.skills) == 2
    assert choose_skill(merged, "请做 customs.fault-detect 定界").id == "customs.fault-detect"
    assert choose_skill(merged, "collect metrics").id == "read_metrics"


def test_merge_card_no_plugins_returns_same():
    registry = PluginRegistry()
    card = _base_card()
    assert registry.merge_card(card) is card


def test_merge_card_rejects_shadowing():
    registry = PluginRegistry()
    registry.register(_data(skill_id="read_metrics"))
    with pytest.raises(LoopError):
        registry.merge_card(_base_card())


def test_load_and_unload(tmp_path):
    registry = PluginRegistry(audit=AuditLog(str(tmp_path / "a.jsonl")))
    registry.register(_data())
    alias = registry.load("customs.fault-detect")
    assert alias.plugin_of == "customs-ops"
    registry.unload("customs-ops")

    with pytest.raises(LoopError) as exc:
        registry.load("customs.fault-detect")
    assert exc.value.code == PLUGIN_UNLOADED
    with pytest.raises(LoopError):
        registry.unload("customs-ops")


def test_register_errors():
    registry = PluginRegistry()
    with pytest.raises(LoopError):
        registry.register(_data(plugin_id=""))  # invalid manifest
    registry.register(_data())
    with pytest.raises(LoopError) as exc:
        registry.register(_data())
    assert exc.value.code == PLUGIN_NOT_FOUND
    with pytest.raises(LoopError):
        registry.load("missing.skill")
    with pytest.raises(LoopError):
        registry.unload("missing")
    with pytest.raises(LoopError):
        registry.get("missing")


def test_get_all_and_register_manifest_instance():
    registry = PluginRegistry()
    from loop.plugins.manifest import PluginManifest

    manifest = PluginManifest.model_validate(_data())
    registry.register(manifest)
    assert len(registry.all()) == 1
    assert registry.get("customs-ops").manifest.version == "0.1.0"


def test_allowed_scopes_enforced():
    from loop.errors import PLUGIN_INVALID

    registry = PluginRegistry(allowed_scopes=frozenset({"other:scope"}))
    with pytest.raises(LoopError) as exc:
        registry.register(_data())
    assert exc.value.code == PLUGIN_INVALID
