"""Official A2UI expressions remain usable under host-side safety limits."""

from __future__ import annotations

import pytest

from loop.a2ui import BASIC_CATALOG_ID, validate_messages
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
    assert exc.value.code == "SCHEMA_INVALID"


def test_unknown_component_is_rejected_by_official_core() -> None:
    messages = _expression_surface("x")
    messages[0]["createSurface"]["components"][0]["component"] = "ArbitraryCode"
    with pytest.raises(LoopError):
        validate_messages(messages)


def test_text_length_limit_is_enforced() -> None:
    messages = _expression_surface("x" * 2001)
    with pytest.raises(LoopError):
        validate_messages(messages)
