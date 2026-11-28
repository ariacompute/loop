"""Official A2UI expressions remain usable under host-side safety limits."""

from __future__ import annotations

import pytest

from loop.a2ui import BASIC_CATALOG_ID, validate_messages
from loop.a2ui.security import _walk, create_message_processor
from loop.errors import LoopError


def _expression_surface(text: object) -> list[dict]:
    return [
        {
            "version": "1.0",
            "createSurface": {
                "surfaceId": "expr",
                "catalogId": BASIC_CATALOG_ID,
                "sendDataModel": True,
                "dataModel": {"x": "hello"},
                "components": [
                    {"id": "root", "component": "Text", "text": text},
                ],
            },
        }
    ]


def test_strict_validation_rejects_orphan_component() -> None:
    from loop.a2ui.generator import thinking

    orphan = {
        "version": "1.0",
        "updateComponents": {
            "surfaceId": "main",
            "components": [{"component": "Text", "id": "orphan", "text": "hidden"}],
        },
    }
    with pytest.raises(LoopError) as cap:
        validate_messages(thinking("x") + [orphan], create_message_processor())
    assert "A2UI" in cap.value.message


def test_official_expression_is_accepted() -> None:
    messages = _expression_surface(
        {"@call": "formatString", "args": {"value": {"@path": "/x"}}}
    )
    assert validate_messages(messages) == messages


def test_dangerous_key_is_rejected_before_core() -> None:
    messages = [
        {
            "version": "1.0",
            "createSurface": {
                "surfaceId": "bad",
                "catalogId": BASIC_CATALOG_ID,
                "dataModel": {"__proto__": {"polluted": True}},
                "components": [{"id": "root", "component": "Text", "text": "x"}],
            },
        }
    ]
    with pytest.raises(LoopError) as exc:
        validate_messages(messages)
    assert exc.value.code == "A2UI_UNSAFE_KEY"


def test_unknown_component_is_rejected_by_official_core() -> None:
    messages = _expression_surface("x")
    messages[0]["createSurface"]["components"][0]["component"] = "ArbitraryCode"
    with pytest.raises(LoopError) as exc:
        validate_messages(messages)
    assert exc.value.code == "A2UI_UNKNOWN_COMPONENT"


def test_host_boundary_error_codes_are_fine_grained() -> None:
    oversized = _expression_surface("x")
    oversized[0]["createSurface"]["dataModel"] = {"blob": "x" * 256_001}
    with pytest.raises(LoopError) as exc:
        validate_messages(oversized)
    assert exc.value.code == "A2UI_PAYLOAD_TOO_LARGE"

    many_components = _expression_surface("x")
    many_components[0]["createSurface"]["components"] = [
        {"id": f"c{index}", "component": "Text", "text": "x"} for index in range(41)
    ]
    with pytest.raises(LoopError) as exc:
        validate_messages(many_components)
    assert exc.value.code == "A2UI_COMPONENT_LIMIT"


def test_text_length_limit_is_enforced() -> None:
    messages = _expression_surface("x" * 2001)
    with pytest.raises(LoopError):
        validate_messages(messages)


def test_host_boundary_rejects_deep_and_large_payloads() -> None:
    deep: dict = {"version": "1.0", "deleteSurface": {"surfaceId": "x"}}
    node = deep["deleteSurface"]
    for _ in range(13):
        node["nested"] = {}
        node = node["nested"]
    with pytest.raises(LoopError):
        validate_messages([deep])

    many_nodes: dict = {
        "version": "1.0",
        "deleteSurface": {"surfaceId": "x", **{f"k{i}": "v" for i in range(401)}},
    }
    with pytest.raises(LoopError):
        validate_messages([many_nodes])

    big_list: dict = {
        "version": "1.0",
        "deleteSurface": {"surfaceId": "x", "items": [0] * 401},
    }
    with pytest.raises(LoopError):
        validate_messages([big_list])

    with pytest.raises(LoopError):
        _walk({1, 2}, 0, [0])


def test_host_boundary_rejects_wrong_message_shapes() -> None:
    with pytest.raises(LoopError):
        validate_messages("not a list")  # type: ignore[arg-type]
    with pytest.raises(LoopError):
        validate_messages([1])  # type: ignore[list-item]


def test_host_boundary_rejects_oversized_message_and_components() -> None:
    with pytest.raises(LoopError):
        validate_messages([{"version": "1.0", "blob": "x" * 300_000}])
    components = [{"id": f"c{i}", "component": "Text", "text": "x"} for i in range(41)]
    with pytest.raises(LoopError):
        validate_messages(
            [{"version": "1.0", "updateComponents": {"surfaceId": "main", "components": components}}]
        )


def test_official_core_rejects_unknown_operation() -> None:
    with pytest.raises(LoopError):
        validate_messages([{"version": "1.0", "bogus": {}}])
