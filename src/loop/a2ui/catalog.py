"""Host-side A2UI 1.0 catalog and payload limits.

The component schemas and expression evaluator come from the official A2UI
core. This module only declares the host's runtime boundaries: which official
catalog is exposed, how large a UI payload may be, and which data-model keys
are unsafe.
"""

from __future__ import annotations

from typing import Final

from a2ui.core.basic_catalog import BasicCatalog

PROTOCOL_VERSION: Final[str] = "1.0"
BASIC_CATALOG_ID: Final[str] = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
MCP_CATALOG_ID: Final[str] = "https://a2ui.org/specification/v1_0/catalogs/mcp/catalog.json"

MAX_PAYLOAD_BYTES: Final[int] = 256_000
MAX_COMPONENTS_PER_MESSAGE: Final[int] = 40
MAX_DATA_NODES: Final[int] = 400
MAX_POINTER_DEPTH: Final[int] = 12
MAX_TEXT_LENGTH: Final[int] = 2_000
MAX_LIST_ITEMS: Final[int] = 50
MAX_TABLE_ROWS: Final[int] = 50

FORBIDDEN_KEYS: Final[frozenset[str]] = frozenset(
    {"__proto__", "constructor", "prototype", "__class__", "__dict__"}
)


def basic_catalog() -> BasicCatalog:
    """Return the official A2UI 1.0 basic catalog."""
    return BasicCatalog(PROTOCOL_VERSION)


def _allowed_components() -> tuple[str, ...]:
    from .official_mcp_catalog import mcp_catalog

    return tuple(sorted({*basic_catalog().components.keys(), *mcp_catalog().components.keys()}))


ALLOWED_COMPONENTS: Final[tuple[str, ...]] = _allowed_components()


def describe() -> dict[str, object]:
    """Catalog snapshot for ``/api/catalog``."""
    catalog = basic_catalog()
    return {
        "version": PROTOCOL_VERSION,
        "catalogId": catalog.catalog_id,
        "mcpCatalogId": MCP_CATALOG_ID,
        "components": sorted(catalog.components.keys()),
        "mcpComponents": sorted(
            key for key in ALLOWED_COMPONENTS if key not in catalog.components
        ),
        "functions": sorted(catalog.functions.keys()),
        "limits": {
            "payloadBytes": MAX_PAYLOAD_BYTES,
            "componentsPerMessage": MAX_COMPONENTS_PER_MESSAGE,
            "dataNodes": MAX_DATA_NODES,
            "pointerDepth": MAX_POINTER_DEPTH,
            "textLength": MAX_TEXT_LENGTH,
            "listItems": MAX_LIST_ITEMS,
            "tableRows": MAX_TABLE_ROWS,
        },
    }
