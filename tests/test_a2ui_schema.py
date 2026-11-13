"""A2UI strict validation: extra fields, unknown components, property allow-list, seq and references."""

from __future__ import annotations

import pytest

from loop.a2ui import A2UIStreamState, UiGenerator, parse_message
from loop.errors import LoopError


def _expect(raw, code: str) -> None:
    with pytest.raises(LoopError) as captured:
        parse_message(raw)
    assert captured.value.code == code


def test_generator_stream_is_valid() -> None:
    generator = UiGenerator()
    messages = [generator.thinking("Collect metrics")]
    messages.extend(
        generator.result(
            "Collect metrics",
            [{"name": "tunnel_rtt_ms", "value": 12.4, "unit": "ms"}],
            source="loop-specialist",
        )
    )
    state = A2UIStreamState()
    for message in messages:
        state.apply(parse_message(message.model_dump(mode="json")))
    assert "root" in state.components
    assert "metrics-card" in state.components
    assert state.seq == messages[-1].seq


def test_message_extra_field_rejected() -> None:
    _expect(
        {
            "seq": 1,
            "op": "create",
            "components": [{"id": "a", "kind": "Text", "props": {"text": "hi"}}],
            "evil": True,
        },
        "SCHEMA_INVALID",
    )


def test_unknown_component_kind_rejected() -> None:
    _expect(
        {
            "seq": 1,
            "op": "create",
            "components": [{"id": "a", "kind": "Script", "props": {}}],
        },
        "UNKNOWN_COMPONENT",
    )


def test_unknown_prop_rejected() -> None:
    _expect(
        {
            "seq": 1,
            "op": "create",
            "components": [
                {"id": "a", "kind": "Text", "props": {"text": "hi", "dangerouslySetInnerHTML": "<b>x</b>"}}
            ],
        },
        "SCHEMA_INVALID",
    )


def test_text_too_long_rejected() -> None:
    _expect(
        {
            "seq": 1,
            "op": "create",
            "components": [{"id": "a", "kind": "Text", "props": {"text": "x" * 2001}}],
        },
        "SCHEMA_INVALID",
    )


def test_duplicate_component_id_rejected() -> None:
    _expect(
        {
            "seq": 1,
            "op": "create",
            "components": [
                {"id": "a", "kind": "Text", "props": {"text": "1"}},
                {"id": "a", "kind": "Text", "props": {"text": "2"}},
            ],
        },
        "SCHEMA_INVALID",
    )


def test_stream_rejects_non_increasing_seq() -> None:
    state = A2UIStreamState()
    first = parse_message(
        {"seq": 2, "op": "create", "components": [{"id": "a", "kind": "Text", "props": {"text": "1"}}]}
    )
    state.apply(first)
    with pytest.raises(LoopError) as captured:
        state.apply(first)
    assert captured.value.code == "SEQ_INVALID"


def test_update_unknown_component_rejected() -> None:
    state = A2UIStreamState()
    message = parse_message(
        {"seq": 1, "op": "update", "components": [{"id": "ghost", "kind": "Text", "props": {"text": "x"}}]}
    )
    with pytest.raises(LoopError) as captured:
        state.apply(message)
    assert captured.value.code == "SCHEMA_INVALID"


def test_dangling_child_rejected() -> None:
    state = A2UIStreamState()
    message = parse_message(
        {
            "seq": 1,
            "op": "create",
            "components": [
                {"id": "card", "kind": "Card", "props": {"title": "t"}, "children": ["missing"]}
            ],
        }
    )
    with pytest.raises(LoopError) as captured:
        state.apply(message)
    assert captured.value.code == "SCHEMA_INVALID"


def test_button_action_must_be_safe_token() -> None:
    _expect(
        {
            "seq": 1,
            "op": "create",
            "components": [
                {"id": "b", "kind": "Button", "props": {"label": "go", "action": "javascript:alert(1)"}}
            ],
        },
        "SCHEMA_INVALID",
    )
