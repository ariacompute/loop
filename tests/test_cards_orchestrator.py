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
    assert orchestrator_card().skill("read_metrics") is not None
    assert specialist_card().skill("write_note").required_scope == "mcp:write"


def test_choose_skill_matches_plugin_by_id():
    card = AgentCard(
        name="x",
        description="d",
        endpoint="x",
        skills=(
            AgentSkill(id="read_metrics", name="read"),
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
        skills=(AgentSkill(id="Ops.Inspect", name="巡检", plugin_of="ext-integrations"),),
    )
    assert choose_skill(card, "run OPS.INSPECT now").id == "Ops.Inspect"


def test_choose_skill_undeclared_returns_none():
    card = AgentCard(name="x", description="d", endpoint="x")
    assert choose_skill(card, "anything") is None
