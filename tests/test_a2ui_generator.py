"""A2UI 1.0 generator output validated by the official core."""

from __future__ import annotations

import json
import re

import pytest

from loop.a2ui import (
    INSIGHT_SURFACE,
    MAIN_SURFACE,
    PROTOCOL_VERSION,
    close,
    denied,
    result,
    thinking,
    validate_messages,
)
from loop.errors import LoopError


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

    components = [
        component
        for message in messages
        for payload in (message.get("createSurface") or {}, message.get("updateComponents") or {})
        for component in payload.get("components", [])
    ]
    assert components
    assert all(re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", component["id"]) for component in components)

    invalid = json.loads(json.dumps(messages))
    invalid[0]["createSurface"]["components"][0]["id"] = "root-flow_status"
    with pytest.raises(LoopError):
        validate_messages(invalid)


def test_generator_denied_is_valid() -> None:
    messages = denied("SCOPE_DENIED", "write requires mcp:write")
    validate_messages([*thinking("Write an ops note"), *messages])
    assert "SCOPE_DENIED" in json.dumps(messages)


def test_denied_after_result_passes_one_strict_processor() -> None:
    from loop.a2ui import create_message_processor

    processor = create_message_processor()
    messages = (
        thinking("collect metrics")
        + result("collect metrics", [{"name": "cpu", "value": 12, "unit": "%"}])
        + denied("GATE_REQUIRED", "human approval was denied")
    )
    validate_messages(messages, processor)
    assert any("deleteSurface" in message for message in messages)
    assert sum(1 for message in messages if "createSurface" in message) == 3


def test_generator_empty_metrics_and_close() -> None:
    messages = thinking("ignored") + result("ignored", [], note=None)
    assert "(no metrics)" in json.dumps(messages)
    validate_messages(messages)

    closed = close()
    assert closed == [
        {"version": PROTOCOL_VERSION, "deleteSurface": {"surfaceId": INSIGHT_SURFACE}}
    ]
    validate_messages(closed)
