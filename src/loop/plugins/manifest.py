"""Strict plugin manifest validation.

A manifest is validated at registration time — not run time. Validation enforces:
- schema/field strictness (extra keys forbidden);
- required scopes are a subset of the platform allowlist (default read-only);
- no dangerous keys anywhere in the mapping;
- all three human gates declared and non-skippable.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

import re

from ..a2ui.catalog import FORBIDDEN_KEYS
from ..components.adapters import ADAPTER_KINDS
from ..config import DEFAULT_SCOPES
from ..errors import PLUGIN_INVALID, LoopError
from ..components.workflow import GATES

REQUIRED_GATES = GATES  # 三闸口必须全部声明且不可关闭
_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")


class PluginSkill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    required_scope: str = "mcp:read"
    entry: str = ""


class AdapterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    env: str = ""
    fallback: str = "mock"

    @field_validator("kind")
    @classmethod
    def _kind_allowed(cls, value: str) -> str:
        if value not in ADAPTER_KINDS:
            raise ValueError(f"adapter kind must be one of {ADAPTER_KINDS}")
        return value

    @field_validator("env")
    @classmethod
    def _env_name(cls, value: str) -> str:
        if value and not _ENV_NAME.fullmatch(value):
            raise ValueError("adapter env must be an uppercase environment variable name")
        return value

    @field_validator("fallback")
    @classmethod
    def _fallback_allowed(cls, value: str) -> str:
        if value != "mock":
            raise ValueError("adapter fallback must be mock")
        return value


class A2UISpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    surfaces: tuple[str, ...] = ("main",)
    theme: str = "default"


class PluginManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    id: str
    version: str = "0.1.0"
    display_name: str = ""
    capabilities: tuple[str, ...] = ()
    required_scopes: tuple[str, ...] = Field(default_factory=lambda: DEFAULT_SCOPES)
    skills: tuple[PluginSkill, ...] = ()
    adapters: tuple[AdapterSpec, ...] = ()
    a2ui: A2UISpec = Field(default_factory=A2UISpec)
    storage: tuple[str, ...] = ()
    gates: tuple[str, ...] = REQUIRED_GATES

    @field_validator("id", "version")
    @classmethod
    def _nonempty(cls, value: str) -> str:
        if not value:
            raise ValueError("id and version must not be empty")
        return value

    @field_validator("gates")
    @classmethod
    def _gates_complete(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if set(value) != set(REQUIRED_GATES):
            raise ValueError("manifest must declare all three gates without disabling any")
        return value

    @field_validator("skills")
    @classmethod
    def _skill_scopes_subset(cls, value: tuple[PluginSkill, ...]) -> tuple[PluginSkill, ...]:
        ids = [skill.id for skill in value]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate skill id")
        return value

    @model_validator(mode="after")
    def _skill_scopes_covered(self) -> PluginManifest:
        for skill in self.skills:
            if skill.required_scope not in self.required_scopes:
                raise ValueError(f"skill {skill.id} scope is not covered by required_scopes")
        return self


def _walk_for_dangerous(value: Any) -> str | None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key in FORBIDDEN_KEYS:
                return str(key)
            found = _walk_for_dangerous(child)
            if found:
                return found
    elif isinstance(value, (list, tuple)):
        for child in value:
            found = _walk_for_dangerous(child)
            if found:
                return found
    return None


def validate_manifest_mapping(
    data: Mapping[str, Any],
    *,
    allowed_scopes: frozenset[str] = frozenset(DEFAULT_SCOPES),
) -> PluginManifest:
    """Validate a raw manifest mapping into a PluginManifest.

    ``allowed_scopes`` is supplied by the platform (from config) at registration;
    it defaults to the read-only default scopes.
    """
    if not isinstance(data, Mapping):
        raise LoopError(PLUGIN_INVALID, "plugin manifest must be a mapping")
    dangerous = _walk_for_dangerous(dict(data))
    if dangerous:
        raise LoopError(PLUGIN_INVALID, "plugin manifest contains a dangerous key", 400, {"key": dangerous})

    manifest = PluginManifest.model_validate(dict(data))

    extra_scopes = set(manifest.required_scopes) - set(allowed_scopes)
    if extra_scopes:
        raise LoopError(
            PLUGIN_INVALID,
            "plugin manifest requests a scope outside the platform allowlist",
            400,
            {"scopes": sorted(extra_scopes)},
        )
    return manifest
