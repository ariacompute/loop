"""A2UI component catalog allow-list."""

from __future__ import annotations

from loop.a2ui import catalog


def test_describe() -> None:
    items = catalog.describe()
    kinds = {item["kind"] for item in items}
    assert kinds == set(catalog.ALLOWED_COMPONENTS)
    card = next(i for i in items if i["kind"] == "Card")
    assert "title" in card["props"]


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
