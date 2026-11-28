"""Plugin registry: register / discover / load / isolate / unload.

Discovery merges plugin skills into the A2A AgentCard (§2.5) so the Card stays
the single capability credential. A plugin never sees a resource directly: the
registry hands back only its declared skill and the kernel routes access.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..a2a.cards import AgentCard, AgentSkill
from ..audit import AuditLog
from pydantic import ValidationError

from ..errors import PLUGIN_INVALID, PLUGIN_NOT_FOUND, PLUGIN_UNLOADED, LoopError
from .lifecycle import Lifecycle
from .manifest import PluginManifest, validate_manifest_mapping


@dataclass
class RegisteredPlugin:
    manifest: PluginManifest
    lifecycle: Lifecycle

    @property
    def id(self) -> str:
        return self.manifest.id

    @property
    def active(self) -> bool:
        """Unloaded plugins must disappear from capability discovery immediately."""
        return self.lifecycle.state != "unloaded"

    def skills(self) -> tuple[PluginSkillAlias, ...]:
        return tuple(
            PluginSkillAlias(skill.id, skill.required_scope, self.id)
            for skill in self.manifest.skills
        )


@dataclass(frozen=True)
class PluginSkillAlias:
    """A plugin skill tagged with its source plugin for AgentCard merging."""

    id: str
    required_scope: str
    plugin_of: str


class PluginRegistry:
    """Dict-backed registry with O(1) lookup and lazy loading."""

    def __init__(
        self,
        *,
        allowed_scopes: frozenset[str] | None = None,
        audit: AuditLog | None = None,
    ) -> None:
        self._plugins: dict[str, RegisteredPlugin] = {}
        self._allowed_scopes = allowed_scopes
        self.audit = audit

    def register(self, data: Mapping[str, Any] | PluginManifest) -> RegisteredPlugin:
        try:
            manifest = (
                data
                if isinstance(data, PluginManifest)
                else validate_manifest_mapping(
                    data,
                    **({"allowed_scopes": self._allowed_scopes} if self._allowed_scopes else {}),
                )
            )
        except ValidationError as exc:
            raise LoopError(PLUGIN_INVALID, "plugin manifest failed validation", 400) from exc
        if manifest.id in self._plugins:
            raise LoopError(PLUGIN_NOT_FOUND, f"plugin {manifest.id} already registered")
        plugin = RegisteredPlugin(manifest=manifest, lifecycle=Lifecycle(manifest.id))
        self._plugins[manifest.id] = plugin
        self._audit(manifest.id, "register", "allow")
        return plugin

    def discover(self) -> tuple[RegisteredPlugin, ...]:
        discovered: list[RegisteredPlugin] = []
        for plugin in self._plugins.values():
            if plugin.lifecycle.state == "registered":
                plugin.lifecycle.discover()
            discovered.append(plugin)
        return tuple(discovered)

    def merge_card(self, card: AgentCard) -> AgentCard:
        """Merge discovered plugin skills into an AgentCard (§2.5).

        Duplicate ids are rejected here — a plugin cannot shadow a kernel skill.
        """
        existing = {s.id for s in card.skills}
        extra: list[AgentSkill] = []
        capabilities = dict(card.capabilities)
        plugin_capabilities = dict(card.plugin_capabilities)
        for plugin in self._plugins.values():
            if not plugin.active:
                continue
            for capability in plugin.manifest.capabilities:
                plugin_capabilities[capability] = True
            for skill in plugin.manifest.skills:
                if skill.id in existing:
                    raise LoopError(PLUGIN_NOT_FOUND, f"plugin skill {skill.id} shadows a declared skill")
                extra.append(
                    AgentSkill(
                        id=skill.id,
                        name=f"{plugin.manifest.display_name or plugin.id}:{skill.id}",
                        description=f"plugin:{plugin.id}",
                        required_scope=skill.required_scope,
                        plugin_of=plugin.id,
                    )
                )
                existing.add(skill.id)
        if not extra:
            return card
        return card.model_copy(
            update={
                "skills": tuple(card.skills) + tuple(extra),
                "capabilities": capabilities,
                "plugin_capabilities": plugin_capabilities,
            }
        )

    def load(self, skill_id: str) -> PluginSkillAlias:
        """Lazy-load the plugin that owns ``skill_id`` and return its isolated alias."""
        for plugin in self._plugins.values():
            for alias in plugin.skills():
                if alias.id == skill_id:
                    if plugin.lifecycle.state == "unloaded":
                        raise LoopError(PLUGIN_UNLOADED, f"plugin {plugin.id} was unloaded")
                    if plugin.lifecycle.state == "registered":
                        plugin.lifecycle.discover()
                    plugin.lifecycle.load()
                    self._audit(plugin.id, "load", "allow")
                    return alias
        raise LoopError(PLUGIN_NOT_FOUND, f"no plugin owns skill {skill_id}")

    def unload(self, plugin_id: str) -> None:
        plugin = self._plugins.get(plugin_id)
        if plugin is None:
            raise LoopError(PLUGIN_NOT_FOUND, f"plugin {plugin_id} not found")
        if plugin.lifecycle.state == "unloaded":
            raise LoopError(PLUGIN_UNLOADED, f"plugin {plugin_id} already unloaded")
        plugin.lifecycle.unload()
        self._audit(plugin_id, "unload", "allow")

    def get(self, plugin_id: str) -> RegisteredPlugin:
        plugin = self._plugins.get(plugin_id)
        if plugin is None:
            raise LoopError(PLUGIN_NOT_FOUND, f"plugin {plugin_id} not found")
        return plugin

    def all(self) -> tuple[RegisteredPlugin, ...]:
        return tuple(self._plugins.values())

    def _audit(self, plugin_id: str, action: str, decision: str) -> None:
        if self.audit is not None:
            self.audit.record(
                layer="plugin",
                action=action,
                decision=decision,
                subject=plugin_id,
                reason_code="OK",
                detail={"plugin": plugin_id},
            )
