"""A2A Agent Card: capability declaration and discovery.

The Card is the only capability credential before delegation — the Orchestrator may only
invoke skills explicitly declared on the Card.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

_STANDARD_CAPABILITIES = frozenset({"streaming", "a2a", "a2ui"})


class AgentSkill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    description: str = ""
    required_scope: str = "mcp:read"
    plugin_of: str = ""  # 扩展字段：来源插件 id；空表示内核技能


class AgentCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    version: str = "0.1.0"
    endpoint: str
    # Standard A2A capabilities only (streaming / a2a / a2ui). Plugin-declared
    # capabilities live in `plugin_capabilities` so the two namespaces cannot be
    # confused by skill discovery.
    capabilities: dict[str, bool] = Field(default_factory=dict)
    plugin_capabilities: dict[str, bool] = Field(default_factory=dict)
    required_scopes: tuple[str, ...] = ()
    skills: tuple[AgentSkill, ...] = ()

    def skill(self, skill_id: str) -> AgentSkill | None:
        for item in self.skills:
            if item.id == skill_id:
                return item
        return None

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def orchestrator_card(endpoint: str = "loop://orchestrator") -> AgentCard:
    return AgentCard(
        name="loop-orchestrator",
        description="Receives user intent, discovers capabilities via Agent Card and delegates to the specialist agent",
        endpoint=endpoint,
        capabilities={"streaming": True, "a2a": True, "a2ui": True},
        required_scopes=("openid", "mcp:read", "mcp:write"),
        skills=(
            AgentSkill(
                id="read_metrics",
                name="Collect metrics",
                description="Delegate read-only metrics collection",
                required_scope="mcp:read",
            ),
            AgentSkill(
                id="write_note",
                name="Write note",
                description="Delegate note writing (requires mcp:write)",
                required_scope="mcp:write",
            ),
        ),
    )


def specialist_card(endpoint: str = "loop://specialist") -> AgentCard:
    return AgentCard(
        name="loop-specialist",
        description="Minimal specialist agent that calls MCP resources over the tailcat tunnel with a token",
        endpoint=endpoint,
        capabilities={"streaming": False, "a2a": True, "a2ui": False},
        required_scopes=("mcp:read", "mcp:write"),
        skills=(
            AgentSkill(
                id="read_metrics",
                name="Read metrics",
                description="Call loop.read_metrics (read-only)",
                required_scope="mcp:read",
            ),
            AgentSkill(
                id="write_note",
                name="Write note",
                description="Call loop.write_note (requires mcp:write)",
                required_scope="mcp:write",
            ),
        ),
    )


def choose_skill(
    card: AgentCard, intent: str, granted_scopes: Iterable[str] | None = None
) -> AgentSkill | None:
    """Select a skill by intent, declared capabilities and caller granted scopes.

    A card that explicitly disables ``a2a`` cannot delegate at all. Plugin skills
    must also be present in the card's capability set (merged from manifests).
    When ``granted_scopes`` is supplied it replaces the card's self-declared
    ``required_scopes`` as the authority for plugin skills — the caller cannot
    escalate by editing a card. Core skills are left to the resource-side gate.
    """
    if card.capabilities and not card.capabilities.get("a2a", True):
        return None
    allowed = set(card.required_scopes) if granted_scopes is None else set(granted_scopes)
    plugin_capabilities = {
        key
        for key, enabled in card.plugin_capabilities.items()
        if enabled and key not in _STANDARD_CAPABILITIES
    }

    def permitted(skill: AgentSkill | None) -> bool:
        if skill is None:
            return False
        # Plugin skills are dispatched in-process, so discovery must check the
        # caller's scopes. Core skills still reach the specialist and the
        # resource-side dual gate, which remains the SCOPE_DENIED authority.
        if skill.plugin_of and skill.required_scope not in allowed:
            return False
        if skill.plugin_of and plugin_capabilities and skill.id not in plugin_capabilities:
            return False
        return True

    lowered = (intent or "").lower()
    for skill in card.skills:
        if skill.plugin_of and skill.id.lower() in lowered:
            return skill if permitted(skill) else None

    wants_write = any(
        token in lowered for token in ("write", "note", "写入", "笔记", "记录")
    )
    wants_read = any(
        token in lowered
        for token in ("metric", "collect", "read", "status", "指标", "采集", "读取", "监控")
    )
    if wants_write:
        skill = card.skill("write_note")
        if permitted(skill):
            return skill
    if wants_read:
        skill = card.skill("read_metrics")
        if permitted(skill):
            return skill
    return None
