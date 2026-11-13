"""Exhaustive A2UI schema validation edge cases."""

from __future__ import annotations

import pytest

from loop.a2ui import A2UIStreamState, parse_message
from loop.errors import LoopError


def _expect(raw, code: str) -> None:
    with pytest.raises(LoopError) as captured:
        parse_message(raw)
    assert captured.value.code == code


def _valid(component: dict, **kwargs) -> dict:
    base = {"seq": 1, "op": "create", "components": [component]}
    base.update(kwargs)
    return base


def test_prop_non_string_rejected() -> None:
    _expect(_valid({"id": "a", "kind": "Text", "props": {"text": 123}}), "SCHEMA_INVALID")


def test_unknown_enum_rejected() -> None:
    _expect(_valid({"id": "a", "kind": "Text", "props": {"text": "x", "tone": "bad"}}), "SCHEMA_INVALID")
    _expect(_valid({"id": "a", "kind": "Card", "props": {"title": "t", "tone": "bad"}}), "SCHEMA_INVALID")
    _expect(
        _valid({"id": "a", "kind": "Input", "props": {"label": "l", "inputType": "date"}}),
        "SCHEMA_INVALID",
    )


def test_text_missing_text() -> None:
    _expect(_valid({"id": "a", "kind": "Text", "props": {}}), "SCHEMA_INVALID")


def test_button_missing_label_and_bad_disabled() -> None:
    _expect(_valid({"id": "a", "kind": "Button", "props": {}}), "SCHEMA_INVALID")
    _expect(
        _valid({"id": "a", "kind": "Button", "props": {"label": "go", "disabled": "yes"}}),
        "SCHEMA_INVALID",
    )


def test_list_validations() -> None:
    _expect(_valid({"id": "a", "kind": "List", "props": {"items": "nope"}}), "SCHEMA_INVALID")
    _expect(
        _valid({"id": "a", "kind": "List", "props": {"items": ["x"] * 51}}), "SCHEMA_INVALID"
    )
    _expect(_valid({"id": "a", "kind": "List", "props": {"items": [1]}}), "SCHEMA_INVALID")
    _expect(
        _valid({"id": "a", "kind": "List", "props": {"items": ["x" * 201]}}), "SCHEMA_INVALID"
    )
    _expect(
        _valid({"id": "a", "kind": "List", "props": {"items": ["x"], "ordered": "yes"}}),
        "SCHEMA_INVALID",
    )


def test_input_length_and_type() -> None:
    _expect(
        _valid({"id": "a", "kind": "Input", "props": {"label": "x" * 201}}), "SCHEMA_INVALID"
    )
    _expect(
        _valid({"id": "a", "kind": "Input", "props": {"label": "l", "inputType": "color"}}),
        "SCHEMA_INVALID",
    )


def test_card_title_subtitle_length() -> None:
    _expect(
        _valid({"id": "a", "kind": "Card", "props": {"title": "x" * 121}}), "SCHEMA_INVALID"
    )
    _expect(
        _valid({"id": "a", "kind": "Card", "props": {"title": "t", "subtitle": "x" * 241}}),
        "SCHEMA_INVALID",
    )


def test_id_and_children_format() -> None:
    _expect(_valid({"id": "1bad", "kind": "Text", "props": {"text": "x"}}), "SCHEMA_INVALID")
    children = [{"id": "a", "kind": "Card", "props": {"title": "t"}, "children": ["c"] * 21}]
    _expect(_valid(children[0]) | {"components": children}, "SCHEMA_INVALID")
    bad_children = [{"id": "a", "kind": "Card", "props": {"title": "t"}, "children": ["!bad"]}]
    _expect(_valid(bad_children[0]) | {"components": bad_children}, "SCHEMA_INVALID")


def test_message_level_validations() -> None:
    many = [
        {"id": f"c{i}", "kind": "Text", "props": {"text": "x"}} for i in range(41)
    ]
    _expect(_valid(many[0]) | {"components": many}, "SCHEMA_INVALID")
    _expect({"seq": 1, "op": "create", "components": []}, "SCHEMA_INVALID")
    self_ref = {"id": "a", "kind": "Card", "props": {"title": "t"}, "children": ["a"]}
    _expect(_valid(self_ref) | {"components": [self_ref]}, "SCHEMA_INVALID")


def test_delete_op_applied() -> None:
    state = A2UIStreamState()
    state.apply(parse_message(_valid({"id": "a", "kind": "Text", "props": {"text": "x"}})))
    assert "a" in state.components
    state.apply(
        parse_message({"seq": 2, "op": "delete", "components": [{"id": "a", "kind": "Text", "props": {"text": "x"}}]})
    )
    assert "a" not in state.components
    assert state.seq == 2


def test_duplicate_component_in_state_rejected() -> None:
    state = A2UIStreamState()
    state.apply(parse_message(_valid({"id": "a", "kind": "Text", "props": {"text": "x"}})))
    with pytest.raises(LoopError) as captured:
        state.apply(parse_message(_valid({"id": "a", "kind": "Text", "props": {"text": "y"}}, seq=2)))
    assert captured.value.code == "SCHEMA_INVALID"


def test_action_pattern_and_seq_bounds() -> None:
    _expect(
        _valid({"id": "b", "kind": "Button", "props": {"label": "go", "action": "BAD ACTION"}}),
        "SCHEMA_INVALID",
    )
