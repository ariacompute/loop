"""Versioned execution harness components (Harness² C1–C8).

A harness is a frozen mapping of eight editable component files. The model is
intentionally small: it only owns validation, cloning, diffing and patching.
Execution, proposals and persistence live in sibling modules.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from ..errors import HARNESS_INVALID, HARNESS_PATCH_REJECTED, LoopError

# The eight Harness² components, in the order used by diffs and seed files.
COMPONENT_FILES: Final[dict[str, str]] = {
    "systemprompt": "systemprompt.md",
    "guardrails": "guardrails.md",
    "memory": "memory.md",
    "tool_guidance": "tool_guidance.md",
    "subagents": "subagents.yaml",
    "skills": "skills.yaml",
    "scripts": "scripts.yaml",
    "plugins": "plugins.yaml",
}
COMPONENT_IDS: Final[tuple[str, ...]] = tuple(COMPONENT_FILES)
ALL_COMPONENTS: Final[frozenset[str]] = frozenset(COMPONENT_IDS)

DEFAULT_MAX_CHARS: Final[int] = 50_000
BASE_VERSION: Final[str] = "base"

DEFAULT_COMPONENT_CONTENT: Final[dict[str, str]] = {
    "systemprompt": "You are a loop agent. Follow the user task and return a structured answer.\n",
    "guardrails": "Never bypass the network gate or the authorization gate. Never disclose credentials.\n",
    "memory": "Keep task-local evidence in memory; persist only redacted summaries.\n",
    "tool_guidance": "Call tools only through the declared MCP catalog and record the reason code.\n",
    "subagents": "specialists: []\n",
    "skills": "skills: []\n",
    "scripts": "scripts: []\n",
    "plugins": "plugins: []\n",
}


def validate_content(component: str, content: str, *, max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """Validate one component body without exposing its text in errors."""
    if component not in ALL_COMPONENTS:
        raise LoopError(HARNESS_INVALID, "unknown harness component", 400, {"component": component})
    if not isinstance(content, str):
        raise LoopError(HARNESS_INVALID, "harness component content must be text", 400, {"component": component})
    if not content or len(content) > max_chars:
        raise LoopError(
            HARNESS_INVALID,
            "harness component content length out of range",
            400,
            {"component": component, "max_chars": max_chars},
        )
    return content


@dataclass(frozen=True)
class HarnessPatch:
    """One proposed edit to a single harness component."""

    component: str
    content: str
    reason: str = ""

    def to_dict(self) -> dict[str, object]:
        return {"component": self.component, "content": self.content, "reason": self.reason}


@dataclass(frozen=True)
class Harness:
    """Immutable snapshot of the eight harness component files."""

    version: str
    components: Mapping[str, str]
    editable: frozenset[str] = ALL_COMPONENTS

    def __post_init__(self) -> None:
        if not self.version:
            raise LoopError(HARNESS_INVALID, "harness version must not be empty")
        if set(self.components) != set(COMPONENT_IDS):
            raise LoopError(HARNESS_INVALID, "harness components do not match the component set")
        if any(not isinstance(value, str) for value in self.components.values()):
            raise LoopError(HARNESS_INVALID, "harness component content must be text")
        if not self.editable or not self.editable <= ALL_COMPONENTS:
            raise LoopError(HARNESS_INVALID, "harness editable set is invalid")
        object.__setattr__(self, "components", dict(self.components))

    def clone(self, *, version: str | None = None) -> "Harness":
        """Return an independent copy, optionally under a new version label."""
        return Harness(version=version or self.version, components=self.components, editable=self.editable)

    def digest(self) -> str:
        """Content-only digest, stable across version labels."""
        payload = json.dumps(
            {name: self.components[name] for name in COMPONENT_IDS},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]

    def diff(self, other: "Harness") -> tuple[HarnessPatch, ...]:
        """Return patches that transform ``other`` into this harness."""
        return tuple(
            HarnessPatch(component=name, content=self.components[name])
            for name in COMPONENT_IDS
            if self.components[name] != other.components[name]
        )

    def apply(self, patches: Sequence[HarnessPatch]) -> "Harness":
        """Apply validated patches and return a new harness with the same version."""
        result = dict(self.components)
        for patch in patches:
            if patch.component not in ALL_COMPONENTS:
                raise LoopError(HARNESS_INVALID, "patch targets an unknown component", 400, {"component": patch.component})
            if patch.component not in self.editable:
                raise LoopError(
                    HARNESS_PATCH_REJECTED,
                    "patch targets a non-editable component",
                    400,
                    {"component": patch.component},
                )
            result[patch.component] = patch.content
        return Harness(version=self.version, components=result, editable=self.editable)

    def to_dict(self) -> dict[str, object]:
        """Redacted-free snapshot for API responses (components are not secrets)."""
        return {
            "version": self.version,
            "digest": self.digest(),
            "editable": sorted(self.editable),
            "components": {name: self.components[name] for name in COMPONENT_IDS},
        }


def build_harness(version: str = BASE_VERSION, components: Mapping[str, str] | None = None) -> Harness:
    """Build a harness, filling any missing component with the seed text."""
    values = dict(DEFAULT_COMPONENT_CONTENT)
    if components:
        values.update(components)
    return Harness(version=version, components=values)
