"""A2UI v0.9 component catalog allow-list."""

from __future__ import annotations

from loop.a2ui import catalog


def test_describe() -> None:
    items = catalog.describe()
    kinds = {item["kind"] for item in items}
    assert kinds == set(catalog.ALLOWED_COMPONENTS)
    card = next(i for i in items if i["kind"] == "Card")
    assert "title" in card["props"]
    assert card["structural"] == ["id", "component", "children", "visible"]


def test_extended_components_present() -> None:
    for kind in ("Table", "Progress", "Badge", "Tabs", "Form", "Column", "TextField", "Divider"):
        assert kind in catalog.ALLOWED_COMPONENTS
        assert kind in catalog.ALLOWED_PROPS


def test_required_props() -> None:
    assert "text" in catalog.REQUIRED_PROPS["Text"]
    assert catalog.REQUIRED_PROPS["Table"] == frozenset({"columns", "rows"})


def test_is_allowed() -> None:
    assert catalog.is_allowed("Card") is True
    assert catalog.is_allowed("Script") is False


def test_constants() -> None:
    assert "mcp:read" not in catalog.TONES
    assert "neutral" in catalog.TONES
    assert "body" in catalog.TEXT_VARIANTS
    assert "email" in catalog.INPUT_TYPES
    assert catalog.MAX_COMPONENTS_PER_MESSAGE == 40
    assert catalog.MAX_TEXT_LENGTH == 2000
    assert catalog.MAX_TABLE_ROWS == 50
