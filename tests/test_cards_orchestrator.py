"""Tests for AgentCard plugin_of extension and plugin-aware skill routing."""

from __future__ import annotations

from loop.a2a.cards import (
    AgentCard,
    AgentSkill,
    choose_skill,
    orchestrator_card,
    specialist_card,
)


def test_agent_skill_plugin_of_default_and_explicit():
    base = AgentSkill(id="a", name="A")
    assert base.plugin_of == ""
    plugin_skill = AgentSkill(id="b", name="B", plugin_of="ext-integrations")
    assert plugin_skill.plugin_of == "ext-integrations"


def test_cards_still_have_legacy_skills():
    card = orchestrator_card()
    assert card.skill("read_metrics") is not None
    assert card.skill("missing") is None
    assert specialist_card().skill("write_note").required_scope == "mcp:write"


def test_choose_skill_matches_plugin_by_id():
    card = AgentCard(
        name="x",
        description="d",
        endpoint="x",
        required_scopes=("mcp:read",),
        skills=(
            AgentSkill(id="read_metrics", name="read", required_scope="mcp:read"),
            AgentSkill(id="ops.fault-detect", name="定界", plugin_of="ext-integrations"),
        ),
    )
    assert choose_skill(card, "执行 ops.fault-detect").plugin_of == "ext-integrations"
    assert choose_skill(card, "读取指标").id == "read_metrics"


def test_choose_skill_plugin_case_insensitive():
    card = AgentCard(
        name="x",
        description="d",
        endpoint="x",
        required_scopes=("mcp:read",),
        skills=(AgentSkill(id="Ops.Inspect", name="巡检", plugin_of="ext-integrations"),),
    )
    assert choose_skill(card, "run OPS.INSPECT now").id == "Ops.Inspect"


def test_capabilities_and_granted_scopes_filter_skills():
    card = AgentCard(
        name="x",
        description="d",
        endpoint="x",
        capabilities={"a2a": True},
        plugin_capabilities={"ops.fault-detect": True},
        required_scopes=("mcp:read", "mcp:write"),
        skills=(
            AgentSkill(id="read_metrics", name="read", required_scope="mcp:read"),
            AgentSkill(id="write_note", name="write", required_scope="mcp:write"),
            AgentSkill(id="ops.fault-detect", name="detect", plugin_of="ext-integrations"),
            AgentSkill(id="ops.other", name="other", plugin_of="ext-integrations"),
        ),
    )
    assert choose_skill(card, "run ops.fault-detect", granted_scopes=("mcp:read",)).id == "ops.fault-detect"
    assert choose_skill(card, "run ops.fault-detect", granted_scopes=()) is None
    assert choose_skill(card, "run ops.other") is None
    # Core skills stay delegated to the resource-side dual gate (SCOPE_DENIED).
    assert choose_skill(card, "write a note", granted_scopes=("mcp:read",)).id == "write_note"
    assert choose_skill(card.model_copy(update={"capabilities": {"a2a": False}}), "collect metrics") is None


def test_choose_skill_undeclared_returns_none():
    card = AgentCard(name="x", description="d", endpoint="x")
    assert choose_skill(card, "anything") is None

    read_only = AgentCard(
        name="x",
        description="d",
        endpoint="x",
        required_scopes=("mcp:read",),
        skills=(AgentSkill(id="read_metrics", name="read", required_scope="mcp:read"),),
    )
    assert choose_skill(read_only, "请做 X、Y、Z") is None
    assert choose_skill(read_only, "write a note") is None
    assert choose_skill(read_only, "读取指标").id == "read_metrics"

    undeclared_scope = AgentCard(
        name="x",
        description="d",
        endpoint="x",
        required_scopes=("mcp:read",),
        skills=(AgentSkill(id="ops.inspect", name="inspect", required_scope="admin:all", plugin_of="ext"),),
    )
    assert choose_skill(undeclared_scope, "run ops.inspect") is None
