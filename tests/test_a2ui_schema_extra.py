"""Exhaustive A2UI v0.9 property validation edge cases."""

from __future__ import annotations

import pytest

from loop.a2ui import parse_message
from loop.errors import LoopError


def _update(component: dict) -> dict:
    return {
        "seq": 1,
        "version": "v0.9",
        "updateComponents": {"surfaceId": "main", "components": [component]},
    }


def _expect(component: dict, code: str = "SCHEMA_INVALID") -> None:
    with pytest.raises(LoopError) as captured:
        parse_message(_update(component))
    assert captured.value.code == code


def test_prop_non_string_rejected() -> None:
    _expect({"id": "a", "component": "Text", "text": 123})


def test_unknown_enum_rejected() -> None:
    _expect({"id": "a", "component": "Text", "text": "x", "tone": "bad"})
    _expect({"id": "a", "component": "Card", "title": "t", "tone": "bad"})
    _expect({"id": "a", "component": "TextField", "label": "l", "inputType": "date"})


def test_text_binding_accepted_and_missing_rejected() -> None:
    parse_message(_update({"id": "a", "component": "Text", "text": {"path": "/x"}}))
    _expect({"id": "a", "component": "Text"})


def test_button_missing_label_and_bad_disabled() -> None:
    _expect({"id": "a", "component": "Button"})
    _expect({"id": "a", "component": "Button", "label": "go", "disabled": "yes"})


def test_list_validations() -> None:
    _expect({"id": "a", "component": "List", "items": "nope"})
    _expect({"id": "a", "component": "List", "items": ["x"] * 51})
    _expect({"id": "a", "component": "List", "items": [1]})
    _expect({"id": "a", "component": "List", "items": ["x" * 201]})
    _expect({"id": "a", "component": "List", "items": ["x"], "ordered": "yes"})
    parse_message(_update({"id": "a", "component": "List", "items": {"path": "/items"}}))


def test_input_length_and_type() -> None:
    _expect({"id": "a", "component": "TextField", "label": "x" * 201})
    _expect({"id": "a", "component": "TextField", "label": "l", "inputType": "color"})


def test_card_title_subtitle_length() -> None:
    _expect({"id": "a", "component": "Card", "title": "x" * 121})
    _expect({"id": "a", "component": "Card", "title": "t", "subtitle": "x" * 241})


def test_id_and_children_format() -> None:
    _expect({"id": "1bad", "component": "Text", "text": "x"})
    _expect({"id": "a", "component": "Card", "title": "t", "children": ["c"] * 51})
    _expect({"id": "a", "component": "Card", "title": "t", "children": ["!bad"]})


def test_table_and_tabs_validation() -> None:
    _expect({"id": "a", "component": "Table", "columns": [{"key": "k", "label": "L"}], "rows": [1]})
    _expect({"id": "a", "component": "Table", "columns": [], "rows": []})
    _expect({"id": "a", "component": "Tabs", "tabs": [{"id": "t", "label": "L"}]})
    parse_message(
        _update(
            {
                "id": "a",
                "component": "Table",
                "columns": [{"key": "k", "label": "L"}],
                "rows": {"path": "/metrics"},
            }
        )
    )


def test_visibility_validation() -> None:
    parse_message(_update({"id": "a", "component": "Badge", "text": "x", "visible": {"path": "/ok"}}))
    _expect({"id": "a", "component": "Badge", "text": "x", "visible": {"evil": 1}})


def test_message_level_validations() -> None:
    with pytest.raises(LoopError):
        parse_message(
            {
                "seq": 1,
                "updateComponents": {
                    "surfaceId": "main",
                    "components": [{"id": f"c{i}", "component": "Text", "text": "x"} for i in range(41)],
                },
            }
        )
    with pytest.raises(LoopError):
        parse_message({"seq": 1, "updateComponents": {"surfaceId": "main", "components": []}})


def test_action_pattern_and_seq_bounds() -> None:
    _expect({"id": "b", "component": "Button", "label": "go", "action": "BAD ACTION"})
    with pytest.raises(LoopError):
        parse_message({"seq": 0, "version": "v0.9", "createSurface": {"surfaceId": "main"}, "extra": 1})
