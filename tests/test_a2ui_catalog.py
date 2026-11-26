"""Host catalog snapshot and official component names."""

from __future__ import annotations

from loop.a2ui import ALLOWED_COMPONENTS, MCP_CATALOG_ID, basic_catalog, describe


def test_describe_uses_official_catalog() -> None:
    snapshot = describe()
    assert snapshot["version"] == "1.0"
    assert snapshot["catalogId"] == basic_catalog().catalog_id
    assert snapshot["mcpCatalogId"] == MCP_CATALOG_ID
    assert "Card" in snapshot["components"]
    assert "Button" in snapshot["components"]
    assert snapshot["limits"]["componentsPerMessage"] == 40


def test_allowed_components_come_from_official_catalog() -> None:
    assert "Text" in ALLOWED_COMPONENTS
    assert "Tabs" in ALLOWED_COMPONENTS
    assert "createSurface" not in ALLOWED_COMPONENTS


def test_official_mcp_catalog_is_registered() -> None:
    snapshot = describe()
    assert "McpApp" in ALLOWED_COMPONENTS
    assert "McpApp" in snapshot["mcpComponents"]
    assert "McpApp" not in snapshot["components"]
