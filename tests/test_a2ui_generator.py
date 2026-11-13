"""Deterministic A2UI generator behavior."""

from __future__ import annotations

from loop.a2ui import UiGenerator


def test_thinking_and_denied() -> None:
    gen = UiGenerator()
    assert gen.seq == 0
    msg = gen.thinking("Collect metrics")
    assert msg.seq == 1
    assert msg.components[0].id == "root"
    denied = gen.denied("SCOPE_DENIED", "missing scope")
    assert denied.components[0].props["tone"] == "danger"
    assert "SCOPE_DENIED" in denied.components[0].props["text"]


def test_result_with_note_and_no_metrics() -> None:
    gen = UiGenerator()
    gen.thinking("x")
    messages = gen.result(
        "write a note", [{"name": "n", "value": 1}], source="spec", note="Note written; 3 notes in total"
    )
    summary = messages[0].components[0].props["text"]
    assert "spec" in summary
    items = messages[1].components[1].props["items"]
    assert any("Note written" in item for item in items)

    gen2 = UiGenerator()
    gen2.thinking("x")
    empty = gen2.result("intent", [], source="spec")
    list_props = empty[1].components[1].props["items"]
    assert list_props == ["(no metrics)"]


def test_reset() -> None:
    gen = UiGenerator()
    gen.thinking("x")
    assert gen.seq == 1
    gen.reset()
    assert gen.seq == 0
