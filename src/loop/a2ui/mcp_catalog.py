"""Bridge MCP tool results/UI resources into A2UI 1.0 messages.

This module only extracts and validates UI data returned by MCP tools. It never
decides whether a tool may run; that remains the sole responsibility of
``loop.mcp.guard.Guard.verify_request``.
"""

from __future__ import annotations

import json
from typing import Any, Iterator

from .security import validate_messages

_UI_KEYS = ("a2uiMessages", "a2ui", "messages", "uiResource")
_VERSIONS = {"1.0"}


def _candidates(value: Any) -> Iterator[Any]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _candidates(child)
    elif isinstance(value, list):
        for child in value:
            yield from _candidates(child)
    elif isinstance(value, str) and value.lstrip().startswith("{"):
        try:
            decoded = json.loads(value)
        except ValueError:
            return
        yield from _candidates(decoded)


def extract_messages(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Return A2UI 1.0 messages embedded anywhere in an MCP tool result."""
    found: list[dict[str, Any]] = []
    for candidate in _candidates(result):
        for key in _UI_KEYS:
            payload = candidate.get(key)
            if not isinstance(payload, list):
                continue
            for item in payload:
                if isinstance(item, dict) and str(item.get("version")) in _VERSIONS:
                    found.append(item)
    if not found:
        return []
    return validate_messages(found)
