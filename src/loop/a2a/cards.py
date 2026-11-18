"""A2A Agent Card: capability declaration and discovery.

The Card is the only capability credential before delegation — the Orchestrator may only
invoke skills explicitly declared on the Card.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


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
    capabilities: dict[str, bool] = Field(default_factory=dict)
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
        required_scopes=("mcp:read",),
        skills=(
            AgentSkill(id="read_metrics", name="Collect metrics", description="Delegate read-only metrics collection"),
            AgentSkill(id="write_note", name="Write note", description="Delegate note writing (requires mcp:write)"),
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


def choose_skill(card: AgentCard, intent: str) -> AgentSkill | None:
    """Select a skill by intent; returns None if undeclared (caller should refuse delegation).

    Plugin skills (those with ``plugin_of``) are matched first by an explicit
    skill-id token in the intent, so a merged card can route to plugin skills
    without changing the legacy read_metrics / write_note behaviour.
    """
    lowered = (intent or "").lower()
    for skill in card.skills:
        if skill.plugin_of and skill.id.lower() in lowered:
            return skill
    wants_write = any(token in lowered for token in ("write", "note"))
    target = "write_note" if wants_write else "read_metrics"
    return card.skill(target)
