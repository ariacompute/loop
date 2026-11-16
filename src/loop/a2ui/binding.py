"""Restricted JSON Pointer binding evaluation for the A2UI loop profile.

Everything here is pure data lookup: there is no expression language, no ``eval``,
no Python attribute access driven by agent input. A binding is only a ``{"path":
"/a/b"}`` object; a conditional is only ``{"path": ..., "equals": <scalar>}``.
Paths are validated to safe segments and capped in depth so a malicious agent
cannot walk prototype chains or exhaust the renderer.
"""

from __future__ import annotations

import re
from typing import Any, Final

from ..errors import BINDING_INVALID, LoopError
from .catalog import DATA_SCALARS, MAX_POINTER_DEPTH

_SEGMENT: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_\-]{0,63}$")
_INDEX: Final[re.Pattern[str]] = re.compile(r"^\d{1,4}$")
_FORBIDDEN: Final[frozenset[str]] = frozenset(
    {"__proto__", "constructor", "prototype", "__class__", "__dict__"}
)
MISSING: Final[object] = object()


def parse_pointer(pointer: str) -> tuple[str, ...]:
    """Split a JSON Pointer into validated segments.

    Accepts root paths (``/a/b``) and list-relative paths (``name``). Rejects
    escapes, empty segments (except the root ``/``) and unsafe keys.
    """
    if not isinstance(pointer, str) or len(pointer) > 512:
        raise LoopError(BINDING_INVALID, "Binding path must be a short string", 400)
    if pointer == "":
        return ()
    body = pointer[1:] if pointer.startswith("/") else pointer
    if body == "":
        return ()
    parts = body.split("/")
    if len(parts) > MAX_POINTER_DEPTH:
        raise LoopError(BINDING_INVALID, "Binding path is too deep", 400)
    for part in parts:
        if part == "" or part in _FORBIDDEN or not _SEGMENT.match(part):
            raise LoopError(BINDING_INVALID, "Binding path has an unsafe segment", 400)
    return tuple(parts)


def resolve_path(
    data: Any, pointer: str, item: Any = None, *, root: Any = None
) -> Any:
    """Resolve ``pointer`` against ``data`` (or ``item`` for relative paths).

    A leading ``/`` always resolves from the surface root; a relative path
    resolves from ``item`` when supplied (dynamic-list template row).
    """
    parts = parse_pointer(pointer)
    if not parts:
        return data
    current: Any = data if pointer.startswith("/") or item is None else item
    for part in parts:
        if isinstance(current, dict):
            if part not in current:
                return MISSING
            current = current[part]
        elif isinstance(current, (list, tuple)):
            if not _INDEX.match(part) or int(part) >= len(current):
                return MISSING
            current = current[int(part)]
        else:
            return MISSING
    return current


def resolve_value(value: Any, data: Any, item: Any = None) -> Any:
    """Resolve a literal-or-``{"path": ...}`` binding to its concrete value."""
    if isinstance(value, dict) and set(value) == {"path"}:
        found = resolve_path(data, value["path"], item)
        return None if found is MISSING else found
    return value


def is_visible(condition: Any, data: Any, item: Any = None) -> bool:
    """Evaluate a conditional visibility descriptor; default visible.

    Accepted forms: absent/``None`` (visible), a bool literal, or a single-key
    ``{"path": ...}`` / two-key ``{"path": ..., "equals": <scalar>}`` object.
    Any other shape fails closed to hidden.
    """
    if condition is None:
        return True
    if isinstance(condition, bool):
        return condition
    if isinstance(condition, dict) and set(condition) <= {"path", "equals"}:
        if "path" not in condition:
            return False
        found = resolve_path(data, condition["path"], item)
        if found is MISSING:
            return False
        if "equals" in condition:
            expected = condition["equals"]
            if not isinstance(expected, DATA_SCALARS):
                return False
            return found == expected
        return bool(found)
    return False


def upsert(data: dict[str, Any], pointer: str, value: Any, *, delete: bool = False) -> None:
    """JSON-Pointer upsert/delete on a surface data model, in place.

    Missing intermediate objects are created; ``delete=True`` removes the leaf.
    The whole-root pointer ``/`` replaces or clears the model.
    """
    parts = parse_pointer(pointer)
    if not parts:
        data.clear()
        if not delete:
            if not isinstance(value, dict):
                raise LoopError(BINDING_INVALID, "Root data model must be an object", 400)
            data.update(value)
        return
    current: dict[str, Any] = data
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    leaf = parts[-1]
    if delete:
        current.pop(leaf, None)
    else:
        current[leaf] = value


def count_nodes(value: Any, depth: int = 0) -> int:
    """Count data-model nodes with depth guard, for size limiting."""
    if depth > MAX_POINTER_DEPTH:
        raise LoopError(BINDING_INVALID, "Data model is too deep", 400)
    if isinstance(value, DATA_SCALARS):
        return 1
    if isinstance(value, (list, tuple)):
        return 1 + sum(count_nodes(child, depth + 1) for child in value)
    if isinstance(value, dict):
        return 1 + sum(count_nodes(child, depth + 1) for child in value.values())
    raise LoopError(BINDING_INVALID, "Data model contains a non-JSON value", 400)
