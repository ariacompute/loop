"""Deterministic A2UI v0.9 generator behavior."""

from __future__ import annotations

from loop.a2ui import A2UIStreamState, UiGenerator, parse_message


def _apply(messages) -> A2UIStreamState:
    state = A2UIStreamState()
    for message in messages:
        state.apply(parse_message(message.to_wire()))
    return state


def test_thinking_opens_surfaces_and_data() -> None:
    gen = UiGenerator()
    assert gen.seq == 0
    messages = gen.thinking("Collect metrics")
    assert [m.kind for m in messages] == ["createSurface", "updateDataModel", "updateComponents"]
    assert messages[0].seq == 1
    state = _apply(messages)
    assert state.surfaces["main"].data_model["workflow"]["phase"] == "thinking"


def test_thinking_and_denied() -> None:
    gen = UiGenerator()
    gen.thinking("x")
    denied = gen.denied("SCOPE_DENIED", "missing scope")
    assert denied[-1].kind == "updateComponents"
    component = denied[-1].updateComponents.components[0].to_wire()
    assert component["tone"] == "danger"
    assert "SCOPE_DENIED" in component["text"]


def test_result_emits_binding_and_extended_components() -> None:
    gen = UiGenerator()
    messages = list(gen.thinking("x"))
    messages.extend(
        gen.result(
            "collect metrics",
            [{"name": "n", "value": 1, "unit": "%"}],
            source="spec",
            note="Note written; 3 notes in total",
        )
    )
    kinds = [m.kind for m in messages]
    assert "updateDataModel" in kinds
    assert kinds.count("createSurface") == 2  # main + insights surfaces
    state = _apply(messages)
    wires = [c for c in state.surfaces["main"].components.values()]
    component_kinds = {c["component"] for c in wires}
    assert {"Table", "Progress", "Badge", "Tabs", "List"}.issubset(component_kinds)
    table = next(c for c in wires if c["component"] == "Table")
    assert table["rows"] == {"path": "/metrics"}
    assert any("Note written" in item for c in wires if c["component"] == "List" for item in c["items"])
    assert "insights" in state.surfaces


def test_result_no_metrics_fallback() -> None:
    gen = UiGenerator()
    messages = list(gen.thinking("x"))
    messages.extend(gen.result("intent", [], source="spec"))
    state = _apply(messages)
    listed = [c for c in state.surfaces["main"].components.values() if c["component"] == "List"]
    assert listed[0]["items"] == ["(no metrics)"]


def test_reset() -> None:
    gen = UiGenerator()
    gen.thinking("x")
    assert gen.seq == 3
    gen.reset()
    assert gen.seq == 0


def test_close_emits_delete_surface() -> None:
    gen = UiGenerator()
    gen.thinking("x")
    message = gen.close()
    assert message.kind == "deleteSurface"
    assert message.deleteSurface.surfaceId == "insights"
