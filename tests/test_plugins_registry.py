"""Tests for plugin registration, discovery, skill merging and unloading."""

from __future__ import annotations

import pytest

from loop.a2a.cards import AgentCard, choose_skill
from loop.audit import AuditLog
from loop.errors import PLUGIN_NOT_FOUND, PLUGIN_UNLOADED, LoopError
from loop.plugins.manifest import REQUIRED_GATES
from loop.plugins.registry import PluginRegistry


def _data(plugin_id="ext-integrations", skill_id="ops.fault-detect"):
    return {
        "id": plugin_id,
        "version": "0.1.0",
        "display_name": "外部系统",
        "capabilities": [skill_id],
        "required_scopes": ["mcp:read"],
        "skills": [{"id": skill_id, "required_scope": "mcp:read", "entry": "fault/detect.py"}],
        "gates": list(REQUIRED_GATES),
    }


def _base_card():
    return AgentCard(
        name="loop-orchestrator",
        description="d",
        endpoint="loop://orchestrator",
        required_scopes=("mcp:read",),
        skills=(__import__("loop.a2a.cards", fromlist=["AgentSkill"]).AgentSkill(id="read_metrics", name="read"),),
    )


def test_register_discover_merge_and_route(tmp_path):
    registry = PluginRegistry(audit=AuditLog(str(tmp_path / "a.jsonl")))
    plugin = registry.register(_data())
    assert plugin.id == "ext-integrations"
    assert plugin.skills()[0].plugin_of == "ext-integrations"

    discovered = registry.discover()
    assert len(discovered) == 1
    assert discovered[0].lifecycle.state == "discovered"
    assert [item.lifecycle.state for item in registry.discover()] == ["discovered"]

    merged = registry.merge_card(_base_card())
    assert len(merged.skills) == 2
    assert "ops.fault-detect" in merged.plugin_capabilities
    assert "ops.fault-detect" not in merged.capabilities
    assert choose_skill(merged, "请做 ops.fault-detect 定界").id == "ops.fault-detect"
    assert choose_skill(merged, "collect metrics").id == "read_metrics"


def test_unload_removes_capability_from_merged_card():
    registry = PluginRegistry(audit=AuditLog())
    registry.register(_data())
    merged = registry.merge_card(_base_card())
    assert len(merged.skills) == 2

    registry.unload("ext-integrations")
    after = registry.merge_card(_base_card())
    assert len(after.skills) == 1
    assert choose_skill(after, "请做 ops.fault-detect") is None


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
    alias = registry.load("ops.fault-detect")
    assert alias.plugin_of == "ext-integrations"
    registry.unload("ext-integrations")

    with pytest.raises(LoopError) as exc:
        registry.load("ops.fault-detect")
    assert exc.value.code == PLUGIN_UNLOADED
    with pytest.raises(LoopError):
        registry.unload("ext-integrations")


def test_load_after_discover_skips_rediscovery(tmp_path):
    registry = PluginRegistry(audit=AuditLog(str(tmp_path / "a.jsonl")))
    registry.register(_data())
    registry.discover()
    assert registry.load("ops.fault-detect").plugin_of == "ext-integrations"
    assert registry.all()[0].lifecycle.state == "loaded"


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
    assert registry.get("ext-integrations").manifest.version == "0.1.0"


def test_allowed_scopes_enforced():
    from loop.errors import PLUGIN_INVALID

    registry = PluginRegistry(allowed_scopes=frozenset({"other:scope"}))
    with pytest.raises(LoopError) as exc:
        registry.register(_data())
    assert exc.value.code == PLUGIN_INVALID
