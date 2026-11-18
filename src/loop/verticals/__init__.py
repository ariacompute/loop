"""Vertical-domain packages. Each package is a plugin's domain logic.

The platform kernel/components/plugins never import these; the runtime loads a
vertical package only when its manifest is registered. This keeps the dependency
direction one-way (domain -> platform, never platform -> domain).
"""

from __future__ import annotations

from . import customs

__all__ = ["customs"]
