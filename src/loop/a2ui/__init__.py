"""呈现层：A2UI Transport 最小子集、组件白名单与确定性生成器。"""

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
