"""Presentation layer: minimal A2UI Transport subset, component allow-list and deterministic generator."""

from .catalog import ALLOWED_COMPONENTS, ALLOWED_PROPS, describe
from .generator import UiGenerator
from .schema import (
    A2UIComponent,
    A2UIMessage,
    A2UIStreamState,
    ComponentKind,
    MessageOp,
    parse_message,
)

__all__ = [
    "ALLOWED_COMPONENTS",
    "ALLOWED_PROPS",
    "describe",
    "UiGenerator",
    "A2UIComponent",
    "A2UIMessage",
    "A2UIStreamState",
    "ComponentKind",
    "MessageOp",
    "parse_message",
]
