"""Strict validation model for the minimal A2UI Transport subset.

Hard constraints:
- extra="forbid": any extra field is rejected outright (prevents model-hallucinated smuggling).
- Components/properties must hit the catalog allow-list.
- props may only carry scalars / string arrays, never executable content.
- seq is strictly increasing; component ids are globally unique; child references must already exist.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..errors import SCHEMA_INVALID, UNKNOWN_COMPONENT, LoopError
from .catalog import (
    ALLOWED_PROPS,
    INPUT_TYPES,
    MAX_COMPONENTS_PER_MESSAGE,
    MAX_LIST_ITEM_LENGTH,
    MAX_LIST_ITEMS,
    MAX_TEXT_LENGTH,
    TEXT_VARIANTS,
    TONES,
)

ComponentKind = Literal["Card", "Text", "Button", "Input", "List"]
MessageOp = Literal["create", "update", "delete"]

ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{0,63}$")
ACTION_PATTERN = re.compile(r"^[a-z][a-z0-9_:.\-]{0,63}$")
SEQ_INVALID = "SEQ_INVALID"


def _require_str(value: Any, field: str, max_len: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    if len(value) > max_len:
        raise ValueError(f"{field} exceeds the length limit {max_len}")
    return value


def _check_enum(value: Any, allowed: frozenset[str], field: str) -> None:
    if value not in allowed:
        raise ValueError(f"{field} has an invalid value: {value!r}; allowed {sorted(allowed)}")


def _validate_props(kind: str, props: dict[str, Any]) -> None:
    if kind == "Card":
        if "title" in props:
            _require_str(props["title"], "title", 120)
        if "subtitle" in props:
            _require_str(props["subtitle"], "subtitle", 240)
        if "tone" in props:
            _check_enum(props["tone"], TONES, "tone")
    elif kind == "Text":
        if "text" not in props:
            raise ValueError("Text must provide text")
        _require_str(props["text"], "text", MAX_TEXT_LENGTH)
        if "variant" in props:
            _check_enum(props["variant"], TEXT_VARIANTS, "variant")
        if "tone" in props:
            _check_enum(props["tone"], TONES, "tone")
    elif kind == "Button":
        if "label" not in props:
            raise ValueError("Button must provide label")
        _require_str(props["label"], "label", 60)
        if "action" in props:
            action = _require_str(props["action"], "action", 64)
            if not ACTION_PATTERN.match(action):
                raise ValueError("action syntax is invalid (only lowercase letters/digits/:_-. allowed)")
        if "disabled" in props and not isinstance(props["disabled"], bool):
            raise ValueError("disabled must be a boolean")
    elif kind == "Input":
        for key in ("label", "placeholder", "value", "name"):
            if key in props:
                _require_str(props[key], key, 200)
        if "inputType" in props:
            _check_enum(props["inputType"], INPUT_TYPES, "inputType")
    elif kind == "List":
        items = props.get("items", [])
        if not isinstance(items, (list, tuple)):
            raise ValueError("items must be a list")
        if len(items) > MAX_LIST_ITEMS:
            raise ValueError(f"items exceeds the limit {MAX_LIST_ITEMS}")
        for item in items:
            if not isinstance(item, str):
                raise ValueError("items elements must be strings")
            if len(item) > MAX_LIST_ITEM_LENGTH:
                raise ValueError("items element is too long")
        if "ordered" in props and not isinstance(props["ordered"], bool):
            raise ValueError("ordered must be a boolean")


class A2UIComponent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    kind: ComponentKind
    props: dict[str, Any] = Field(default_factory=dict)
    children: tuple[str, ...] | None = None

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not ID_PATTERN.match(value):
            raise ValueError("Component id is invalid (letter-first; only letters/digits/_/-)")
        return value

    @field_validator("children")
    @classmethod
    def _check_children(cls, value: tuple[str, ...] | None) -> tuple[str, ...] | None:
        if value is None:
            return None
        if len(value) > 20:
            raise ValueError("children exceeds the limit 20")
        for child in value:
            if not ID_PATTERN.match(child):
                raise ValueError(f"Child component id is invalid: {child}")
        return value

    @model_validator(mode="after")
    def _check_props(self) -> "A2UIComponent":
        unknown = set(self.props) - ALLOWED_PROPS[self.kind]
        if unknown:
            raise ValueError(f"{self.kind} does not allow properties: {sorted(unknown)}")
        _validate_props(self.kind, self.props)
        return self


class A2UIMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal["0.1"] = "0.1"
    seq: int = Field(ge=0, le=1_000_000)
    op: MessageOp
    components: tuple[A2UIComponent, ...] = ()
    data: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _check_message(self) -> "A2UIMessage":
        if len(self.components) > MAX_COMPONENTS_PER_MESSAGE:
            raise ValueError(f"Single-message component count exceeds {MAX_COMPONENTS_PER_MESSAGE}")
        if not self.components:
            raise ValueError(f"{self.op} operation must include at least one component")
        ids = [component.id for component in self.components]
        if len(ids) != len(set(ids)):
            raise ValueError("Component ids must be unique within a message")
        for component in self.components:
            for child in component.children or ():
                if child == component.id:
                    raise ValueError("A component cannot reference itself")
        return self


def parse_message(raw: Any) -> A2UIMessage:
    """Parse and strictly validate; map errors to stable error codes."""
    try:
        return A2UIMessage.model_validate(raw)
    except ValidationError as exc:
        errors = exc.errors()
        unknown_kind = any("kind" in [str(part) for part in err.get("loc", ())] for err in errors)
        code = UNKNOWN_COMPONENT if unknown_kind else SCHEMA_INVALID
        brief = [
            {"loc": list(err.get("loc", ())), "msg": str(err.get("msg", ""))}
            for err in errors[:6]
        ]
        raise LoopError(code, "UI message failed schema validation", 400, {"errors": brief}) from exc


class A2UIStreamState:
    """Apply messages in order, maintain the component set; reject out-of-order and dangling references."""

    def __init__(self) -> None:
        self._seq = -1
        self._components: dict[str, A2UIComponent] = {}

    @property
    def seq(self) -> int:
        return self._seq

    @property
    def components(self) -> dict[str, A2UIComponent]:
        return dict(self._components)

    def apply(self, message: A2UIMessage) -> A2UIMessage:
        if message.seq <= self._seq:
            raise LoopError(
                SEQ_INVALID, f"Message seq must increase: current {self._seq}, received {message.seq}", 400
            )

        incoming = {component.id for component in message.components}
        known = set(self._components)
        for component in message.components:
            for child in component.children or ():
                if child not in known and child not in incoming:
                    raise LoopError(SCHEMA_INVALID, f"Reference to unknown child component: {child}", 400)

        if message.op == "create":
            for component in message.components:
                if component.id in self._components:
                    raise LoopError(SCHEMA_INVALID, f"Component already exists: {component.id}", 400)
                self._components[component.id] = component
        elif message.op == "update":
            for component in message.components:
                if component.id not in self._components:
                    raise LoopError(SCHEMA_INVALID, f"Component to update does not exist: {component.id}", 400)
                self._components[component.id] = component
        else:
            for component in message.components:
                self._components.pop(component.id, None)

        self._seq = message.seq
        return message
