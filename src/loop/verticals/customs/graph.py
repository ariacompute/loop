"""F2: 8 种关系 + 3 场景 Bundle（本体语义，首期可降级为简化影响面）。"""

from __future__ import annotations

from typing import Any

RELATIONS: tuple[str, ...] = (
    "depends_on",
    "affects",
    "runs_on",
    "hosts",
    "connects_to",
    "belongs_to",
    "mitigated_by",
    "owned_by",
)

SCENARIOS: tuple[str, ...] = ("gpu-cluster", "network-core", "business-line")


def judge(intent: str) -> dict[str, Any]:
    lowered = (intent or "").lower()
    relation = next((r for r in RELATIONS if r in lowered), "affects")
    return {
        "text": f"图谱联判：关系类型 {relation}",
        "severity": "info",
        "category": "graph",
        "reason": "按场景 Bundle 简化影响面（首期降级实现）",
        "confidence": 0.78,
        "citations": ["okf:/bundle-gpu-cluster.md"],
        "relation": relation,
    }
