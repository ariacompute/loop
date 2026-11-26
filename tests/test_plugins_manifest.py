"""Tests for strict plugin manifest validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from loop.errors import PLUGIN_INVALID, LoopError
from loop.plugins.manifest import (
    REQUIRED_GATES,
    PluginManifest,
    validate_manifest_mapping,
)


def _manifest(**overrides):
    data = {
        "schema_version": "1.0",
        "id": "ext-integrations",
        "version": "0.1.0",
        "display_name": "外部系统集成",
        "capabilities": ["ops.fault-detect"],
        "required_scopes": ["mcp:read"],
        "skills": [
            {"id": "ops.fault-detect", "required_scope": "mcp:read", "entry": "fault/detect.py"}
        ],
        "adapters": [{"kind": "monitor", "env": "MON_URL", "fallback": "mock"}],
        "a2ui": {"surfaces": ["main", "insights"], "theme": "ops-tech"},
        "storage": ["knowledge:memory"],
        "gates": list(REQUIRED_GATES),
    }
    data.update(overrides)
    return data


def test_valid_manifest():
    manifest = validate_manifest_mapping(_manifest())
    assert manifest.id == "ext-integrations"
    assert len(manifest.skills) == 1
    assert manifest.a2ui.theme == "ops-tech"
    assert manifest.gates == REQUIRED_GATES


def test_manifest_defaults():
    manifest = PluginManifest(id="x", version="1")
    assert manifest.required_scopes == ("openid", "mcp:read")
    assert manifest.a2ui.surfaces == ("main",)
    assert manifest.gates == REQUIRED_GATES


def test_non_mapping_rejected():
    with pytest.raises(LoopError) as exc:
        validate_manifest_mapping(["not", "a", "mapping"])
    assert exc.value.code == PLUGIN_INVALID


def test_dangerous_key_rejected():
    data = _manifest()
    data["a2ui"]["__proto__"] = "evil"
    with pytest.raises(LoopError) as exc:
        validate_manifest_mapping(data)
    assert exc.value.code == PLUGIN_INVALID
    assert exc.value.detail["key"] == "__proto__"


def test_dangerous_key_nested_in_list():
    data = _manifest()
    data["adapters"] = [{"constructor": "evil"}]
    with pytest.raises(LoopError):
        validate_manifest_mapping(data)


@pytest.mark.parametrize(
    "adapter",
    [
        {"kind": "unknown", "env": "MON_URL", "fallback": "mock"},
        {"kind": "monitor", "env": "bad-name", "fallback": "mock"},
        {"kind": "monitor", "env": "MON_URL", "fallback": "error"},
    ],
)
def test_adapter_spec_validation(adapter):
    data = _manifest(adapters=[adapter])
    with pytest.raises(ValidationError):
        validate_manifest_mapping(data)


def test_scope_outside_allowlist_rejected():
    data = _manifest(required_scopes=["mcp:write"], skills=[])
    with pytest.raises(LoopError) as exc:
        validate_manifest_mapping(data)
    assert exc.value.code == PLUGIN_INVALID
    assert "scopes" in exc.value.detail


def test_custom_allowlist():
    data = _manifest(required_scopes=["custom:scope"], skills=[])
    manifest = validate_manifest_mapping(data, allowed_scopes=frozenset({"custom:scope"}))
    assert manifest.required_scopes == ("custom:scope",)


def test_gates_incomplete_rejected():
    data = _manifest(gates=["before_dispatch"])
    with pytest.raises(ValidationError):
        validate_manifest_mapping(data)


def test_empty_id_rejected():
    with pytest.raises(ValidationError):
        PluginManifest(id="", version="1")


def test_extra_field_rejected():
    data = _manifest(surprise=1)
    with pytest.raises(ValidationError):
        validate_manifest_mapping(data)


def test_duplicate_skill_ids_rejected():
    data = _manifest(
        skills=[
            {"id": "same", "required_scope": "mcp:read"},
            {"id": "same", "required_scope": "mcp:read"},
        ]
    )
    with pytest.raises(ValidationError):
        validate_manifest_mapping(data)


def test_skill_scope_not_covered_rejected():
    data = _manifest(skills=[{"id": "s", "required_scope": "mcp:read"}], required_scopes=[])
    with pytest.raises(ValidationError):
        validate_manifest_mapping(data)


def test_plugin_manifest_direct_scope_not_enforced_at_model():
    # Scope allowlist is a boundary (registry) concern; the model validates structure.
    manifest = PluginManifest.model_validate(_manifest(required_scopes=["mcp:write"], skills=[]))
    assert manifest.required_scopes == ("mcp:write",)
