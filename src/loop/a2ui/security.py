"""Host-side safety checks around the official A2UI 1.0 core."""

from __future__ import annotations

import json
import re
from typing import Any

from a2ui.core import STRICT_VALIDATION, MessageProcessor, MessageProcessorOptions
from a2ui.core.exceptions import A2uiError

from ..errors import (
    A2UI_COMPONENT_LIMIT,
    A2UI_PAYLOAD_TOO_LARGE,
    A2UI_UNSAFE_KEY,
    A2UI_UNKNOWN_COMPONENT,
    SCHEMA_INVALID,
    LoopError,
)
from .catalog import (
    ALLOWED_COMPONENTS,
    FORBIDDEN_KEYS,
    MAX_COMPONENTS_PER_MESSAGE,
    MAX_DATA_NODES,
    MAX_PAYLOAD_BYTES,
    MAX_POINTER_DEPTH,
    MAX_TEXT_LENGTH,
    basic_catalog,
)
from .official_mcp_catalog import mcp_catalog

# The browser-side A2UI core applies a UAX #31 identifier check to component ids.
# Keep the server-side host boundary on the same ASCII-safe subset so an invalid
# id is rejected before it reaches the renderer.
COMPONENT_ID_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _walk(value: Any, depth: int, nodes: list[int]) -> None:
    if depth > MAX_POINTER_DEPTH:
        raise LoopError(SCHEMA_INVALID, "A2UI payload is too deep", 400)
    nodes[0] += 1
    if nodes[0] > MAX_DATA_NODES:
        raise LoopError(SCHEMA_INVALID, "A2UI payload has too many nodes", 400)
    if isinstance(value, str):
        if len(value) > MAX_TEXT_LENGTH:
            raise LoopError(SCHEMA_INVALID, "A2UI string exceeds length limit", 400)
        return
    if isinstance(value, (int, float, bool)) or value is None:
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str) or key in FORBIDDEN_KEYS:
                raise LoopError(A2UI_UNSAFE_KEY, "A2UI payload contains an unsafe key", 400)
            _walk(child, depth + 1, nodes)
        return
    if isinstance(value, (list, tuple)):
        if len(value) > MAX_DATA_NODES:
            raise LoopError(SCHEMA_INVALID, "A2UI payload list is too large", 400)
        for child in value:
            _walk(child, depth + 1, nodes)
        return
    raise LoopError(SCHEMA_INVALID, "A2UI payload contains a non-JSON value", 400)


def create_message_processor() -> MessageProcessor:
    """Create an official-core validator with strict schema and graph checks."""
    options = MessageProcessorOptions(validation_config=STRICT_VALIDATION)
    return MessageProcessor(catalogs=[basic_catalog(), mcp_catalog()], options=options)


def validate_messages(
    messages: list[dict[str, Any]], processor: MessageProcessor | None = None
) -> list[dict[str, Any]]:
    """Validate A2UI 1.0 messages with the official core plus host limits."""
    if not isinstance(messages, list):
        raise LoopError(SCHEMA_INVALID, "A2UI messages must be a list", 400)

    validator = processor or create_message_processor()
    for message in messages:
        if not isinstance(message, dict):
            raise LoopError(SCHEMA_INVALID, "A2UI message must be an object", 400)
        if len(json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise LoopError(A2UI_PAYLOAD_TOO_LARGE, "A2UI message exceeds byte limit", 400)
        components = (message.get("createSurface") or {}).get("components") or []
        components += (message.get("updateComponents") or {}).get("components") or []
        if len(components) > MAX_COMPONENTS_PER_MESSAGE:
            raise LoopError(A2UI_COMPONENT_LIMIT, "A2UI message has too many components", 400)
        for component in components:
            name = component.get("component") if isinstance(component, dict) else None
            if name not in ALLOWED_COMPONENTS:
                raise LoopError(A2UI_UNKNOWN_COMPONENT, f"Unknown A2UI component: {name}", 400)
            component_id = component.get("id") if isinstance(component, dict) else None
            if not isinstance(component_id, str) or not COMPONENT_ID_PATTERN.match(component_id):
                raise LoopError(
                    SCHEMA_INVALID,
                    f"A2UI component id must be a valid identifier: {component_id!r}",
                    400,
                )
        _walk(message, 0, [0])
        try:
            validator.process_messages([message])
        except (A2uiError, ValueError, TypeError, KeyError) as exc:
            raise LoopError(SCHEMA_INVALID, "A2UI message failed official validation", 400) from exc
    return messages
