"""Presentation layer: A2UI v0.9 loop profile with strict validation, component allow-list and deterministic generator."""

from .binding import (
    MISSING,
    count_nodes,
    is_visible,
    parse_pointer,
    resolve_path,
    resolve_value,
    upsert,
)
from .catalog import ALLOWED_COMPONENTS, ALLOWED_PROPS, describe, is_allowed
from .generator import INSIGHT_SURFACE, MAIN_SURFACE, UiGenerator
from .schema import (
    ENVELOPE_KEYS,
    A2UIComponent,
    A2UIMessage,
    A2UIStreamState,
    ActionMessage,
    CreateSurface,
    DeleteSurface,
    SurfaceState,
    UpdateComponents,
    UpdateDataModel,
    parse_message,
)

__all__ = [
    "ALLOWED_COMPONENTS",
    "ALLOWED_PROPS",
    "describe",
    "is_allowed",
    "UiGenerator",
    "MAIN_SURFACE",
    "INSIGHT_SURFACE",
    "A2UIComponent",
    "A2UIMessage",
    "A2UIStreamState",
    "SurfaceState",
    "ActionMessage",
    "CreateSurface",
    "DeleteSurface",
    "UpdateComponents",
    "UpdateDataModel",
    "ENVELOPE_KEYS",
    "parse_message",
    "MISSING",
    "parse_pointer",
    "resolve_path",
    "resolve_value",
    "is_visible",
    "upsert",
    "count_nodes",
]
