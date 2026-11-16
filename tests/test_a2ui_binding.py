"""Restricted JSON Pointer binding, two-way values, context, visibility and dynamic lists."""

from __future__ import annotations

import pytest

from loop.a2ui import MISSING, is_visible, parse_pointer, resolve_path, resolve_value, upsert
from loop.errors import LoopError


def test_parse_pointer_root_and_segments() -> None:
    assert parse_pointer("/") == ()
    assert parse_pointer("") == ()
    assert parse_pointer("/a/b") == ("a", "b")
    assert parse_pointer("name") == ("name",)


@pytest.mark.parametrize("pointer", ["/a//b", "/__proto__/x", "/../x", "/a/../b", "/a b"])
def test_unsafe_pointers_rejected(pointer: str) -> None:
    with pytest.raises(LoopError) as captured:
        parse_pointer(pointer)
    assert captured.value.code == "BINDING_INVALID"


def test_resolve_root_and_relative() -> None:
    data = {"a": {"b": 7}, "list": [{"name": "x"}]}
    assert resolve_path(data, "/a/b") == 7
    assert resolve_path(data, "/a/missing") is MISSING
    assert resolve_path(data, "/list/0/name") == "x"
    assert resolve_path(data, "name", item={"name": "row"}) == "row"


def test_resolve_value_binding_and_literal() -> None:
    data = {"x": 42}
    assert resolve_value({"path": "/x"}, data) == 42
    assert resolve_value({"path": "/missing"}, data) is None
    assert resolve_value("literal", data) == "literal"


def test_visibility_forms() -> None:
    data = {"show": True, "flag": "on", "n": 2}
    assert is_visible(None, data) is True
    assert is_visible(False, data) is False
    assert is_visible({"path": "/show"}, data) is True
    assert is_visible({"path": "/flag", "equals": "on"}, data) is True
    assert is_visible({"path": "/flag", "equals": "off"}, data) is False
    assert is_visible({"path": "/missing"}, data) is False
    assert is_visible("javascript:alert(1)", data) is False


def test_upsert_creates_intermediates_and_delete() -> None:
    data: dict = {}
    upsert(data, "/a/b/c", 1)
    assert data == {"a": {"b": {"c": 1}}}
    upsert(data, "/a/b/c", 2)
    assert data["a"]["b"]["c"] == 2
    upsert(data, "/a/b/c", None, delete=True)
    assert "c" not in data["a"]["b"]


def test_root_upsert_and_node_limit() -> None:
    data = {"old": 1}
    upsert(data, "/", {"new": 2})
    assert data == {"new": 2}
    with pytest.raises(LoopError):
        upsert(data, "/", [1] * 500)
