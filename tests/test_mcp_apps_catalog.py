"""MCP tool results carrying A2UI messages are validated, never authorized here."""

from __future__ import annotations

import json

from loop.a2ui import extract_messages, mcp_tool_surface
from loop.mcp.server import _execute


def test_extracts_a2ui_messages_from_mcp_result() -> None:
    payload = _execute("loop.read_metrics", {})
    messages = extract_messages(payload)
    assert messages
    assert messages[0]["version"] == "1.0"


def test_non_ui_payload_returns_empty() -> None:
    assert extract_messages({"service": "loop-mcp", "metrics": []}) == []


def test_mcp_tool_surface_uses_official_catalog() -> None:
    messages = mcp_tool_surface("loop.read_metrics", "demo")
    assert messages[0]["createSurface"]["surfaceId"] == "mcp-tool"
    assert "formatString" in str(messages)


def test_non_v1_items_are_ignored() -> None:
    messages = mcp_tool_surface("loop.read_metrics", "demo")
    payload = {
        "a2uiMessages": [
            "not a message",
            {"version": "0.9", "createSurface": {"surfaceId": "legacy"}},
            *messages,
        ]
    }
    assert extract_messages(payload) == messages


def test_extracts_messages_from_json_string_and_ignores_invalid_json() -> None:
    messages = mcp_tool_surface("loop.read_metrics", "demo")
    payload = {
        "nested": json.dumps({"a2uiMessages": messages}),
        "malformed": "{not valid json",
    }
    assert extract_messages(payload) == messages
