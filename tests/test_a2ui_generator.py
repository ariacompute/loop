"""A2UI 1.0 generator output validated by the official core."""

from __future__ import annotations

import json

from loop.a2ui import (
    INSIGHT_SURFACE,
    MAIN_SURFACE,
    PROTOCOL_VERSION,
    denied,
    result,
    thinking,
    validate_messages,
)


def test_generator_emits_valid_v1_surface() -> None:
    messages = thinking("Collect one resource metric") + result(
        "Collect one resource metric",
        [{"name": "cpu", "value": 12, "unit": "%"}],
    )
    assert validate_messages(messages) == messages
    blob = json.dumps(messages, ensure_ascii=False, separators=(",", ":"))
    assert f'"version":"{PROTOCOL_VERSION}"' in blob
    assert MAIN_SURFACE in blob
    assert INSIGHT_SURFACE in blob
    assert '"@call":"formatString"' in blob


def test_generator_denied_is_valid() -> None:
    messages = denied("SCOPE_DENIED", "write requires mcp:write")
    validate_messages([*thinking("Write an ops note"), *messages])
    assert "SCOPE_DENIED" in json.dumps(messages)
