"""A2UI v0.9 strict envelope validation and multi-surface state."""

from __future__ import annotations

import pytest

from loop.a2ui import A2UIStreamState, UiGenerator, parse_message
from loop.errors import LoopError


def _full_stream() -> list:
    gen = UiGenerator()
    messages = list(gen.thinking("Collect metrics"))
    messages.extend(gen.result("Collect metrics", [{"name": "cpu", "value": 12, "unit": "%"}]))
    return messages


def test_generator_stream_is_valid() -> None:
    state = A2UIStreamState()
    for message in _full_stream():
        state.apply(parse_message(message.to_wire()))
    assert "main" in state.surfaces
    assert "insights" in state.surfaces
    assert "root" in state.components
    assert "metrics-card" in state.components
    assert state.surfaces["main"].data_model["metrics"][0]["name"] == "cpu"


def test_exactly_one_operation_required() -> None:
    with pytest.raises(LoopError) as captured:
        parse_message({"seq": 1, "version": "v0.9"})
    assert captured.value.code == "SCHEMA_INVALID"
    with pytest.raises(LoopError):
        parse_message(
            {
                "seq": 1,
                "version": "v0.9",
                "createSurface": {"surfaceId": "main"},
                "deleteSurface": {"surfaceId": "main"},
            }
        )


def test_extra_field_on_envelope_rejected() -> None:
    with pytest.raises(LoopError) as captured:
        parse_message({"seq": 1, "createSurface": {"surfaceId": "main", "evil": 1}})
    assert captured.value.code == "SCHEMA_INVALID"


def test_unknown_component_rejected() -> None:
    with pytest.raises(LoopError) as captured:
        parse_message(
            {
                "seq": 1,
                "updateComponents": {
                    "surfaceId": "main",
                    "components": [{"id": "a", "component": "Script", "text": "x"}],
                },
            }
        )
    assert captured.value.code == "UNKNOWN_COMPONENT"


def test_nested_props_rejected() -> None:
    with pytest.raises(LoopError) as captured:
        parse_message(
            {
                "seq": 1,
                "updateComponents": {
                    "surfaceId": "main",
                    "components": [{"id": "a", "component": "Text", "props": {"text": "x"}}],
                },
            }
        )
    assert captured.value.code == "SCHEMA_INVALID"


def test_missing_required_prop_rejected() -> None:
    with pytest.raises(LoopError):
        parse_message(
            {
                "seq": 1,
                "updateComponents": {
                    "surfaceId": "main",
                    "components": [{"id": "a", "component": "Text"}],
                },
            }
        )


def test_seq_must_increase() -> None:
    state = A2UIStreamState()
    first = parse_message({"seq": 2, "createSurface": {"surfaceId": "main"}})
    state.apply(first)
    with pytest.raises(LoopError) as captured:
        state.apply(first)
    assert captured.value.code == "SEQ_INVALID"


def test_unknown_surface_rejected() -> None:
    state = A2UIStreamState()
    with pytest.raises(LoopError) as captured:
        state.apply(
            parse_message(
                {
                    "seq": 1,
                    "updateComponents": {
                        "surfaceId": "ghost",
                        "components": [{"id": "a", "component": "Text", "text": "x"}],
                    },
                }
            )
        )
    assert captured.value.code == "SURFACE_INVALID"


def test_delete_surface_and_duplicate_surface() -> None:
    state = A2UIStreamState()
    state.apply(parse_message({"seq": 1, "createSurface": {"surfaceId": "main"}}))
    with pytest.raises(LoopError) as captured:
        state.apply(parse_message({"seq": 2, "createSurface": {"surfaceId": "main"}}))
    assert captured.value.code == "SURFACE_INVALID"
    state.apply(parse_message({"seq": 3, "deleteSurface": {"surfaceId": "main"}}))
    assert "main" not in state.surfaces


def test_keyed_patch_update_and_remove() -> None:
    state = A2UIStreamState()
    state.apply(parse_message({"seq": 1, "createSurface": {"surfaceId": "main"}}))
    state.apply(
        parse_message(
            {
                "seq": 2,
                "updateComponents": {
                    "surfaceId": "main",
                    "components": [{"id": "a", "component": "Text", "text": "v1"}],
                },
            }
        )
    )
    state.apply(
        parse_message(
            {
                "seq": 3,
                "updateComponents": {
                    "surfaceId": "main",
                    "components": [{"id": "a", "component": "Text", "text": "v2"}],
                },
            }
        )
    )
    assert state.components["a"]["text"] == "v2"
    state.apply(
        parse_message(
            {"seq": 4, "updateComponents": {"surfaceId": "main", "remove": ["a"]}}
        )
    )
    assert "a" not in state.components


def test_dangling_child_rejected() -> None:
    state = A2UIStreamState()
    state.apply(parse_message({"seq": 1, "createSurface": {"surfaceId": "main"}}))
    with pytest.raises(LoopError) as captured:
        state.apply(
            parse_message(
                {
                    "seq": 2,
                    "updateComponents": {
                        "surfaceId": "main",
                        "components": [
                            {"id": "a", "component": "Card", "title": "t", "children": ["ghost"]}
                        ],
                    },
                }
            )
        )
    assert captured.value.code == "SCHEMA_INVALID"
