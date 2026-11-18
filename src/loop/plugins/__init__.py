"""Plugin framework (P2 of the solution).

A plugin is a strictly-validated manifest plus a set of skills that are merged
into the A2A AgentCard. Plugins never bypass the double gate: they only receive
resource views through the kernel and are routed by declared skills.
"""

from __future__ import annotations

from .manifest import (
    REQUIRED_GATES,
    AdapterSpec,
    A2UISpec,
    PluginManifest,
    PluginSkill,
    validate_manifest_mapping,
)
from .lifecycle import Lifecycle, LifecycleState
from .registry import PluginRegistry, RegisteredPlugin

__all__ = [
    "REQUIRED_GATES",
    "AdapterSpec",
    "A2UISpec",
    "PluginManifest",
    "PluginSkill",
    "validate_manifest_mapping",
    "Lifecycle",
    "LifecycleState",
    "PluginRegistry",
    "RegisteredPlugin",
]
