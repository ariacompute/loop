"""A2UI 1.0 presentation layer built on the official A2UI core."""

from .catalog import (
    ALLOWED_COMPONENTS,
    BASIC_CATALOG_ID,
    MCP_CATALOG_ID,
    PROTOCOL_VERSION,
    basic_catalog,
    describe,
)
from .generator import (
    INSIGHT_SURFACE,
    MAIN_SURFACE,
    close,
    denied,
    four_element,
    mcp_tool_surface,
    result,
    thinking,
)
from .mcp_catalog import extract_messages
from .security import create_message_processor, validate_messages

__all__ = [
    "ALLOWED_COMPONENTS",
    "BASIC_CATALOG_ID",
    "INSIGHT_SURFACE",
    "MAIN_SURFACE",
    "MCP_CATALOG_ID",
    "PROTOCOL_VERSION",
    "basic_catalog",
    "close",
    "create_message_processor",
    "denied",
    "describe",
    "extract_messages",
    "four_element",
    "mcp_tool_surface",
    "result",
    "thinking",
    "validate_messages",
]
