"""Official A2UI MCP catalog, vendored from the locked front-end package.

Source: ``@a2ui/catalog-mcp@0.0.3/catalog.json`` (pinned in ``web/package-lock.json``).
Vendoring avoids a Python-side dependency and lets the server-side core validate
``McpApp`` messages with the same schema the renderer uses.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from a2ui.core import Catalog

from .catalog import MCP_CATALOG_ID, PROTOCOL_VERSION


@lru_cache(maxsize=1)
def mcp_catalog() -> Any:
    """Return the cached official MCP catalog built from its published schema."""
    document = json.loads(
        Path(__file__).with_name("mcp_catalog.json").read_text(encoding="utf-8")
    )
    return Catalog.from_json(
        document, protocol_version=PROTOCOL_VERSION, catalog_id=MCP_CATALOG_ID
    )
