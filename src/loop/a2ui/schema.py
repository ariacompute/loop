"""Strict validation of the A2UI v0.9 loop profile.

Wire format is upstream-compatible: a versioned envelope with exactly one of
createSurface / updateComponents / updateDataModel / deleteSurface / action.
Component properties are flat, bindings are ``{"path": ...}`` objects, and a
surface carries its own data model. Every model is ``extra="forbid"`` — unknown
fields fail closed, never partially applied.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..errors import (
    SCHEMA_INVALID,
    SEQ_INVALID,
    SURFACE_INVALID,
    UNKNOWN_COMPONENT,
    LoopError,
)
from .binding import count_nodes, parse_pointer, upsert
from .catalog import (
    ALLOWED_PROPS,
    INPUT_TYPES,
    MAX_ACTION_NAME_LENGTH,
    MAX_COMPONENTS_PER_MESSAGE,
    MAX_LABEL_LENGTH,
    MAX_LIST_ITEMS,
    MAX_LIST_ITEM_LENGTH,
    MAX_SUBTITLE_LENGTH,
    MAX_TABLE_COLUMNS,
    MAX_TABLE_ROWS,
    MAX_TABS,
    MAX_TEXT_LENGTH,
    REQUIRED_PROPS,
    TAB_ACTIONS,
    TEXT_VARIANTS,
    TONES,
)

ID_PATTERN: re.Pattern[str] = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{0,63}$")
ACTION_PATTERN: re.Pattern[str] = re.compile(
    rf"^[a-z][a-z0-9_:.\-]{{0,{MAX_ACTION_NAME_LENGTH - 1}}}$"
)
ENVELOPE_KEYS: tuple[str, ...] = (
    "createSurface",
    "updateComponents",
    "updateDataModel",
    "deleteSurface",
    "action",
)


def _check_id(value: Any, field: str = "id") -> str:
    if not isinstance(value, str) or not ID_PATTERN.match(value):
        raise ValueError(f"{field} is invalid")
    return value


def _text(value: Any, limit: int, field: str) -> str:
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{field} is invalid or too long")
    return value


def _binding(value: Any) -> bool:
    return isinstance(value, dict) and set(value) == {"path"} and isinstance(value["path"], str)


def _visibility(value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return True
    if isinstance(value, dict) and set(value) <= {"path", "equals"} and "path" in value:
        return isinstance(value["path"], str)
    return False


def _validate_props(kind: str, props: dict[str, Any]) -> None:
    allowed = ALLOWED_PROPS[kind]
    unknown = set(props) - allowed
    if unknown:
        raise ValueError(f"{kind} does not allow properties: {sorted(unknown)}")
    missing = REQUIRED_PROPS.get(kind, frozenset()) - set(props)
    if missing:
        raise ValueError(f"{kind} is missing properties: {sorted(missing)}")

    if "tone" in props and props["tone"] not in TONES:
        raise ValueError("tone has an invalid value")
    if "variant" in props and props["variant"] not in TEXT_VARIANTS:
        raise ValueError("variant has an invalid value")
    if "inputType" in props and props["inputType"] not in INPUT_TYPES:
        raise ValueError("inputType has an invalid value")
    for key, limit in (
        ("title", MAX_LABEL_LENGTH),
        ("subtitle", MAX_SUBTITLE_LENGTH),
        ("text", MAX_TEXT_LENGTH),
        ("label", MAX_LABEL_LENGTH),
        ("placeholder", MAX_LABEL_LENGTH),
        ("name", MAX_LABEL_LENGTH),
        ("caption", MAX_SUBTITLE_LENGTH),
        ("submitLabel", MAX_LABEL_LENGTH),
    ):
        if key in props and not _binding(props[key]):
            _text(props[key], limit, key)
    if "value" in props and not (
        _binding(props["value"])
        or isinstance(props["value"], (str, int, float, bool))
        or props["value"] is None
    ):
        raise ValueError("value must be a scalar or binding")
    if "max" in props and not isinstance(props["max"], (int, float)):
        raise ValueError("max must be a number")
    for key in ("disabled", "ordered"):
        if key in props and not isinstance(props[key], bool):
            raise ValueError(f"{key} must be a boolean")
    if "action" in props and not (
        isinstance(props["action"], str) and ACTION_PATTERN.match(props["action"])
    ):
        raise ValueError("action must be a safe token")
    if "items" in props:
        items = props["items"]
        if _binding(items):
            pass
        elif not isinstance(items, (list, tuple)) or len(items) > MAX_LIST_ITEMS:
            raise ValueError("items must be a bounded list or binding")
        else:
            for item in items:
                _text(item, MAX_LIST_ITEM_LENGTH, "items element")
    if "columns" in props:
        columns = props["columns"]
        if not isinstance(columns, (list, tuple)) or not 1 <= len(columns) <= MAX_TABLE_COLUMNS:
            raise ValueError("columns must be a bounded list")
        for column in columns:
            if not isinstance(column, dict) or set(column) != {"key", "label"}:
                raise ValueError("each column needs key and label")
            _text(column["key"], 64, "column key")
            _text(column["label"], MAX_LABEL_LENGTH, "column label")
    if "rows" in props:
        rows = props["rows"]
        if _binding(rows):
            pass
        elif not isinstance(rows, (list, tuple)) or len(rows) > MAX_TABLE_ROWS:
            raise ValueError("rows must be a bounded list or binding")
        else:
            for row in rows:
                if not isinstance(row, dict) or any(not isinstance(v, (str, int, float, bool, type(None))) for v in row.values()):
                    raise ValueError("table rows only accept scalar cells")
    if "tabs" in props:
        tabs = props["tabs"]
        if not isinstance(tabs, (list, tuple)) or not 1 <= len(tabs) <= MAX_TABS:
            raise ValueError("tabs must be a bounded list")
        for tab in tabs:
            if not isinstance(tab, dict) or set(tab) != {"id", "label", "content"}:
                raise ValueError("each tab needs id, label and content")
            _check_id(tab["id"], "tab id")
            _text(tab["label"], MAX_LABEL_LENGTH, "tab label")
            _check_id(tab["content"], "tab content")
    if "action" in props and kind == "Tabs" and props["action"] not in TAB_ACTIONS:
        raise ValueError("unsupported tab action")


class A2UIComponent(BaseModel):
    """One component; flat props on the wire, validated against the catalog."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    component: str
    children: tuple[Any, ...] | None = None
    visible: Any = None
    props: dict[str, Any] = Field(default_factory=dict, exclude=True)

    @model_validator(mode="before")
    @classmethod
    def _flatten(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if "props" in data:  # nested props form (v0.1) is not accepted in v0.9
            raise ValueError("nested props are not allowed in v0.9")
        structural = {"id", "component", "children", "visible"}
        return {
            **{key: data[key] for key in structural if key in data},
            "props": {key: value for key, value in data.items() if key not in structural},
        }

    @model_validator(mode="after")
    def _check(self) -> "A2UIComponent":
        _check_id(self.id)
        if self.component not in ALLOWED_PROPS:
            raise ValueError(f"unknown component {self.component!r}")
        _validate_props(self.component, self.props)
        if self.children is not None:
            if len(self.children) > MAX_LIST_ITEMS:
                raise ValueError("too many children")
            for child in self.children:
                if isinstance(child, str):
                    _check_id(child, "child id")
                elif isinstance(child, dict) and set(child) == {"path", "componentId"}:
                    parse_pointer(child["path"])
                    _check_id(child["componentId"], "componentId")
                else:
                    raise ValueError("invalid child reference")
        if not _visibility(self.visible):
            raise ValueError("invalid visibility condition")
        return self

    def to_wire(self) -> dict[str, Any]:
        """Serialize to the flat A2UI v0.9 component shape."""
        wire: dict[str, Any] = {"id": self.id, "component": self.component}
        if self.children is not None:
            wire["children"] = list(self.children)
        if self.visible is not None:
            wire["visible"] = self.visible
        wire.update(self.props)
        return wire


class CreateSurface(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    surfaceId: str
    catalogId: str | None = None
    sendDataModel: bool = False

    @model_validator(mode="after")
    def _check(self) -> "CreateSurface":
        _check_id(self.surfaceId, "surfaceId")
        return self


class UpdateComponents(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    surfaceId: str
    components: tuple[A2UIComponent, ...] = ()
    remove: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> "UpdateComponents":
        _check_id(self.surfaceId, "surfaceId")
        if not self.components and not self.remove:
            raise ValueError("updateComponents needs components or remove")
        if len(self.components) > MAX_COMPONENTS_PER_MESSAGE:
            raise ValueError("too many components in one message")
        for item in self.remove:
            _check_id(item, "remove id")
        return self


class UpdateDataModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    surfaceId: str
    path: str
    value: Any = None

    @property
    def has_value(self) -> bool:
        return "value" in self.model_fields_set

    @model_validator(mode="after")
    def _check(self) -> "UpdateDataModel":
        _check_id(self.surfaceId, "surfaceId")
        parse_pointer(self.path)
        if self.has_value:
            count_nodes(self.value)
        return self


class DeleteSurface(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    surfaceId: str

    @model_validator(mode="after")
    def _check(self) -> "DeleteSurface":
        _check_id(self.surfaceId, "surfaceId")
        return self


class ActionMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str
    surfaceId: str
    sourceComponentId: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    timestamp: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "ActionMessage":
        if not ACTION_PATTERN.match(self.name):
            raise ValueError("action name is unsafe")
        _check_id(self.surfaceId, "surfaceId")
        if self.sourceComponentId is not None:
            _check_id(self.sourceComponentId, "sourceComponentId")
        count_nodes(self.context)
        return self


class A2UIMessage(BaseModel):
    """Versioned envelope carrying exactly one A2UI operation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal["v0.9"] = "v0.9"
    seq: int = Field(ge=0, le=1_000_000)
    createSurface: CreateSurface | None = None
    updateComponents: UpdateComponents | None = None
    updateDataModel: UpdateDataModel | None = None
    deleteSurface: DeleteSurface | None = None
    action: ActionMessage | None = None

    @model_validator(mode="after")
    def _one_of(self) -> "A2UIMessage":
        present = [key for key in ENVELOPE_KEYS if getattr(self, key) is not None]
        if len(present) != 1:
            raise ValueError("exactly one A2UI operation is required")
        return self

    @property
    def kind(self) -> str:
        return next(key for key in ENVELOPE_KEYS if getattr(self, key) is not None)

    @property
    def surface_id(self) -> str | None:
        payload = getattr(self, self.kind)
        return getattr(payload, "surfaceId", None)

    def to_wire(self) -> dict[str, Any]:
        wire: dict[str, Any] = {"version": self.version, "seq": self.seq, self.kind: {}}
        if self.kind == "updateComponents":
            payload = self.updateComponents
            wire[self.kind] = {
                "surfaceId": payload.surfaceId,
                "components": [item.to_wire() for item in payload.components],
                "remove": list(payload.remove),
            }
        elif self.kind == "updateDataModel":
            payload = self.updateDataModel
            body: dict[str, Any] = {"surfaceId": payload.surfaceId, "path": payload.path}
            if payload.has_value:
                body["value"] = payload.value
            wire[self.kind] = body
        else:
            wire[self.kind] = getattr(self, self.kind).model_dump(mode="json")
        return wire


def parse_message(raw: Any) -> A2UIMessage:
    try:
        return A2UIMessage.model_validate(raw)
    except (ValidationError, LoopError, ValueError) as exc:
        errors = exc.errors() if isinstance(exc, ValidationError) else []
        components = raw.get("updateComponents", {}) if isinstance(raw, dict) else {}
        items = components.get("components", []) if isinstance(components, dict) else []
        unknown = any(
            isinstance(item, dict) and item.get("component") not in ALLOWED_PROPS
            for item in items
        )
        code = UNKNOWN_COMPONENT if unknown else SCHEMA_INVALID
        brief = [
            {"loc": list(err.get("loc", ())), "msg": str(err.get("msg", ""))}
            for err in errors[:6]
        ]
        raise LoopError(code, "UI message failed schema validation", 400, {"errors": brief}) from exc


class SurfaceState:
    """Component table + data model + seq for one surface."""

    def __init__(self, surface_id: str) -> None:
        self.surface_id = surface_id
        self.components: dict[str, dict[str, Any]] = {}
        self.data_model: dict[str, Any] = {}
        self.seq = -1


class A2UIStreamState:
    """Apply messages in order across surfaces; reject gaps, dangling refs and dup ids."""

    def __init__(self) -> None:
        self._seq = -1
        self._surfaces: dict[str, SurfaceState] = {}

    @property
    def seq(self) -> int:
        return self._seq

    @property
    def surfaces(self) -> dict[str, SurfaceState]:
        return self._surfaces

    @property
    def components(self) -> dict[str, dict[str, Any]]:
        """Union of all surfaces, kept as a compatibility view for tests/tools."""
        merged: dict[str, dict[str, Any]] = {}
        for surface in self._surfaces.values():
            merged.update(surface.components)
        return merged

    def apply(self, message: A2UIMessage) -> A2UIMessage:
        if message.seq <= self._seq:
            raise LoopError(SEQ_INVALID, f"Message seq must increase: {self._seq} -> {message.seq}", 400)
        kind = message.kind
        sid = message.surface_id
        if kind == "createSurface":
            if sid in self._surfaces:
                raise LoopError(SURFACE_INVALID, f"Surface already exists: {sid}", 400)
            self._surfaces[sid] = SurfaceState(sid)
        else:
            surface = self._surfaces.get(sid or "")
            if surface is None:
                raise LoopError(SURFACE_INVALID, f"Unknown surface: {sid}", 400)
            if kind == "deleteSurface":
                del self._surfaces[sid or ""]
            elif kind == "updateComponents":
                self._apply_components(surface, message.updateComponents)
            elif kind == "updateDataModel":
                payload = message.updateDataModel
                upsert(surface.data_model, payload.path, payload.value, delete=not payload.has_value)
                count_nodes(surface.data_model)
        self._seq = message.seq
        return message

    @staticmethod
    def _apply_components(surface: SurfaceState, payload: UpdateComponents) -> None:
        incoming = {item.id: item.to_wire() for item in payload.components}
        known = set(surface.components)
        for item in payload.components:
            for child in item.children or ():
                child_id = child if isinstance(child, str) else child.get("componentId")
                if child_id not in known and child_id not in incoming:
                    raise LoopError(SCHEMA_INVALID, f"Dangling child reference: {child_id}", 400)
        for item_id in payload.remove:
            if item_id not in known:
                raise LoopError(SCHEMA_INVALID, f"Component to remove does not exist: {item_id}", 400)
        for item_id in payload.remove:
            surface.components.pop(item_id, None)
        surface.components.update(incoming)
