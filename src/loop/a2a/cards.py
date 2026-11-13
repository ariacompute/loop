"""A2A Agent Card：能力声明与发现。

Card 是委派前的唯一能力凭据——Orchestrator 只能调用 Card 显式声明的 skill。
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
        description="接收用户意图，按 Agent Card 发现能力并委派专家智能体",
        endpoint=endpoint,
        capabilities={"streaming": True, "a2a": True, "a2ui": True},
        required_scopes=("mcp:read",),
        skills=(
            AgentSkill(id="read_metrics", name="采集指标", description="委派只读指标采集"),
            AgentSkill(id="write_note", name="写入备注", description="委派写入备注（需 mcp:write）"),
        ),
    )


def specialist_card(endpoint: str = "loop://specialist") -> AgentCard:
    return AgentCard(
        name="loop-specialist",
        description="经 tailcat 隧道携令牌调用 MCP 资源的最小专家智能体",
        endpoint=endpoint,
        capabilities={"streaming": False, "a2a": True, "a2ui": False},
        required_scopes=("mcp:read", "mcp:write"),
        skills=(
            AgentSkill(
                id="read_metrics",
                name="读取指标",
                description="调用 loop.read_metrics（只读）",
                required_scope="mcp:read",
            ),
            AgentSkill(
                id="write_note",
                name="写入备注",
                description="调用 loop.write_note（需 mcp:write）",
                required_scope="mcp:write",
            ),
        ),
    )


def choose_skill(card: AgentCard, intent: str) -> AgentSkill | None:
    """按意图选择技能；未声明则返回 None（调用方应拒绝委派）。"""
    lowered = (intent or "").lower()
    wants_write = any(token in lowered for token in ("写", "备注", "note", "write"))
    target = "write_note" if wants_write else "read_metrics"
    return card.skill(target)
