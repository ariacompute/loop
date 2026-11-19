"""Tests for the eight-component harness model."""

from __future__ import annotations

import pytest

from loop.errors import HARNESS_INVALID, HARNESS_PATCH_REJECTED, LoopError
from loop.harness.components import (
    ALL_COMPONENTS,
    COMPONENT_FILES,
    COMPONENT_IDS,
    DEFAULT_COMPONENT_CONTENT,
    DEFAULT_MAX_CHARS,
    Harness,
    HarnessPatch,
    build_harness,
    validate_content,
)


def test_component_catalog() -> None:
    assert len(COMPONENT_IDS) == 8
    assert len(ALL_COMPONENTS) == 8
    assert COMPONENT_FILES["systemprompt"] == "systemprompt.md"
    assert COMPONENT_FILES["plugins"] == "plugins.yaml"


def test_build_harness_defaults_and_override() -> None:
    base = build_harness()
    assert base.version == "base"
    assert base.components == DEFAULT_COMPONENT_CONTENT
    patched = build_harness("h1", {"guardrails": "custom\n"})
    assert patched.components["guardrails"] == "custom\n"
    assert patched.digest() != base.digest()
    assert base.digest() == build_harness().digest()


@pytest.mark.parametrize(
    "component,content,max_chars",
    [
        ("unknown", "x", 100),
        ("memory", 1, 100),  # type: ignore[arg-type]
        ("memory", "", 100),
        ("memory", "x" * 101, 100),
    ],
)
def test_validate_content_rejections(component: str, content: str, max_chars: int) -> None:
    with pytest.raises(LoopError) as exc:
        validate_content(component, content, max_chars=max_chars)
    assert exc.value.code == HARNESS_INVALID


def test_validate_content_accepts() -> None:
    assert validate_content("memory", "m\n", max_chars=10) == "m\n"


def test_harness_post_init_rejections() -> None:
    with pytest.raises(LoopError, match="version"):
        Harness(version="", components=DEFAULT_COMPONENT_CONTENT)
    with pytest.raises(LoopError, match="component set"):
        Harness(version="v", components={"memory": "x"})
    bad_values = dict(DEFAULT_COMPONENT_CONTENT)
    bad_values["memory"] = 1  # type: ignore[assignment]
    with pytest.raises(LoopError, match="must be text"):
        Harness(version="v", components=bad_values)
    with pytest.raises(LoopError):
        Harness(version="v", components=DEFAULT_COMPONENT_CONTENT, editable=frozenset())
    with pytest.raises(LoopError):
        Harness(version="v", components=DEFAULT_COMPONENT_CONTENT, editable=frozenset({"bogus"}))


def test_clone_diff_apply_and_dict() -> None:
    base = build_harness()
    clone = base.clone()
    assert clone.version == base.version
    renamed = base.clone(version="h2")
    assert renamed.version == "h2"
    assert renamed.diff(base) == ()
    patch = HarnessPatch(component="skills", content="skills: [read_metrics]\n", reason="evidence")
    edited = base.apply((patch,))
    patches = edited.diff(base)
    assert len(patches) == 1
    assert patches[0].to_dict()["reason"] == ""
    assert edited.to_dict()["version"] == "base"
    assert set(edited.to_dict()["components"]) == set(COMPONENT_IDS)
    assert "skills" in edited.to_dict()["editable"]
    assert DEFAULT_MAX_CHARS > 0


def test_apply_rejections() -> None:
    base = build_harness()
    with pytest.raises(LoopError) as exc:
        base.apply((HarnessPatch("unknown", "x"),))
    assert exc.value.code == HARNESS_INVALID
    locked = Harness(version="v", components=DEFAULT_COMPONENT_CONTENT, editable=frozenset({"memory"}))
    with pytest.raises(LoopError) as exc:
        locked.apply((HarnessPatch("skills", "x"),))
    assert exc.value.code == HARNESS_PATCH_REJECTED
