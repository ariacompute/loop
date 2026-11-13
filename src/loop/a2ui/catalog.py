"""Component allow-list (Catalog).

Hard constraint: an agent may only use the components and properties declared here; any
undeclared component/property is rejected. The render side likewise only knows this allow-list,
so there is no path for "an unknown component gets executed".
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
    """Catalog snapshot for front-end / documentation display."""
    return [
        {"kind": kind, "props": sorted(ALLOWED_PROPS[kind])} for kind in ALLOWED_COMPONENTS
    ]


def is_allowed(kind: str) -> bool:
    return kind in ALLOWED_COMPONENTS
