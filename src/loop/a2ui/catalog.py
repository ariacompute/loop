"""组件白名单（Catalog）。

硬约束：agent 只能使用这里声明的组件与属性；任何未声明组件/属性一律拒绝。
渲染端同样只认识这份白名单，因此不存在「未知组件被执行」的路径。
"""

from __future__ import annotations

from typing import Final

ALLOWED_COMPONENTS: Final[tuple[str, ...]] = ("Card", "Text", "Button", "Input", "List")

ALLOWED_PROPS: Final[dict[str, frozenset[str]]] = {
    "Card": frozenset({"title", "subtitle", "tone"}),
    "Text": frozenset({"text", "variant", "tone"}),
    "Button": frozenset({"label", "action", "disabled"}),
    "Input": frozenset({"label", "placeholder", "value", "name", "inputType"}),
    "List": frozenset({"items", "ordered"}),
}

TONES: Final[frozenset[str]] = frozenset(
    {"neutral", "info", "success", "warning", "danger"}
)
TEXT_VARIANTS: Final[frozenset[str]] = frozenset({"body", "caption", "heading"})
INPUT_TYPES: Final[frozenset[str]] = frozenset({"text", "number", "password", "email"})

MAX_COMPONENTS_PER_MESSAGE: Final[int] = 40
MAX_TEXT_LENGTH: Final[int] = 2000
MAX_LIST_ITEMS: Final[int] = 50
MAX_LIST_ITEM_LENGTH: Final[int] = 200


def describe() -> list[dict[str, object]]:
    """供前端/文档展示的目录快照。"""
    return [
        {"kind": kind, "props": sorted(ALLOWED_PROPS[kind])} for kind in ALLOWED_COMPONENTS
    ]


def is_allowed(kind: str) -> bool:
    return kind in ALLOWED_COMPONENTS
