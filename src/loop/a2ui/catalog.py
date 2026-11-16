"""Component allow-list (Catalog) for the A2UI v0.9 loop profile.

Hard constraint: an agent may only use components and properties declared here;
anything undeclared is rejected. The renderer mirrors this exact catalog so no
unknown component can ever be executed. Props are flat on the component (aligned
with upstream A2UI v0.9.1); the ``props`` nested form is no longer accepted.
"""

from __future__ import annotations

from typing import Final

# v0.9 loop-profile component kinds. ``Input`` is kept as a deprecated alias of
# ``TextField`` so older demo assets still render; new messages use TextField.
ALLOWED_COMPONENTS: Final[tuple[str, ...]] = (
    "Card",
    "Text",
    "Button",
    "TextField",
    "Input",
    "List",
    "Table",
    "Progress",
    "Badge",
    "Tabs",
    "Form",
    "Column",
    "Divider",
)

ALLOWED_PROPS: Final[dict[str, frozenset[str]]] = {
    "Card": frozenset({"title", "subtitle", "tone", "children"}),
    "Text": frozenset({"text", "variant", "tone", "visible"}),
    "Button": frozenset({"label", "action", "disabled", "tone", "visible"}),
    "TextField": frozenset({"label", "placeholder", "value", "name", "inputType", "tone", "visible"}),
    "Input": frozenset({"label", "placeholder", "value", "name", "inputType", "tone", "visible"}),
    "List": frozenset({"items", "ordered", "tone", "visible"}),
    "Table": frozenset({"columns", "rows", "caption", "tone", "visible"}),
    "Progress": frozenset({"value", "label", "max", "tone", "visible"}),
    "Badge": frozenset({"text", "tone", "visible"}),
    "Tabs": frozenset({"tabs", "active", "tone", "visible"}),
    "Form": frozenset({"title", "submitLabel", "action", "tone", "children", "visible"}),
    "Column": frozenset({"children", "tone", "visible"}),
    "Divider": frozenset({"tone", "visible"}),
}

REQUIRED_PROPS: Final[dict[str, frozenset[str]]] = {
    "Text": frozenset({"text"}),
    "Button": frozenset({"label"}),
    "List": frozenset({"items"}),
    "Table": frozenset({"columns", "rows"}),
    "Badge": frozenset({"text"}),
    "Tabs": frozenset({"tabs"}),
}

TONES: Final[frozenset[str]] = frozenset(
    {"neutral", "info", "success", "warning", "danger"}
)
TEXT_VARIANTS: Final[frozenset[str]] = frozenset({"body", "caption", "heading"})
INPUT_TYPES: Final[frozenset[str]] = frozenset({"text", "number", "password", "email"})
TAB_ACTIONS: Final[frozenset[str]] = frozenset({"select"})

MAX_COMPONENTS_PER_MESSAGE: Final[int] = 40
MAX_TEXT_LENGTH: Final[int] = 2000
MAX_LIST_ITEMS: Final[int] = 50
MAX_LIST_ITEM_LENGTH: Final[int] = 200
MAX_TABLE_ROWS: Final[int] = 50
MAX_TABLE_COLUMNS: Final[int] = 8
MAX_TABS: Final[int] = 8
MAX_POINTER_DEPTH: Final[int] = 12
MAX_DATA_NODES: Final[int] = 400
MAX_LABEL_LENGTH: Final[int] = 120
MAX_SUBTITLE_LENGTH: Final[int] = 240
MAX_ACTION_NAME_LENGTH: Final[int] = 64

# surface 数据模型允许的节点类型：仅标量、列表与字典，绝不承载可执行内容。
DATA_SCALARS: Final[tuple[type, ...]] = (str, int, float, bool, type(None))


def describe() -> list[dict[str, object]]:
    """Catalog snapshot for ``/api/catalog`` and documentation display."""
    return [
        {
            "kind": kind,
            "props": sorted(ALLOWED_PROPS[kind] - {"children", "visible"}),
            "required": sorted(REQUIRED_PROPS.get(kind, frozenset())),
            "structural": ["id", "component", "children", "visible"],
        }
        for kind in ALLOWED_COMPONENTS
    ]


def is_allowed(kind: str) -> bool:
    return kind in ALLOWED_COMPONENTS
