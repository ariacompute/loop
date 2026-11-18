"""F1: 8 类资产模型（领域语义，仅数据定义）。"""

from __future__ import annotations

KINDS: tuple[str, ...] = (
    "compute",
    "storage",
    "network",
    "security",
    "business_line",
    "gpu",
    "rack",
    "queue",
)

IMPORT_TEMPLATE: tuple[str, ...] = ("id", "kind", "name", "attributes")


def validate_kind(kind: str) -> bool:
    return kind in KINDS
