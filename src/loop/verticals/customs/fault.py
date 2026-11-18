"""F4: 告警定界规则（规则优先于概率，输出四要素所需的结果映射）。"""

from __future__ import annotations

from typing import Any

_OOM = ("oom", "显存", "memory", "溢出")
_NETWORK = ("network", "网络", "丢包", "latency")


def judge(intent: str) -> dict[str, Any]:
    """Rule-first adjudication; low-confidence results force a human gate."""
    lowered = (intent or "").lower()
    if any(token in lowered for token in _OOM):
        return {
            "text": "根因为计算节点显存溢出",
            "severity": "high",
            "category": "resource",
            "reason": "显存利用率接近上限并伴随 OOM 日志",
            "confidence": 0.86,
            "citations": ["okf:/incident-gpu.md", "artifact://task/42/log"],
        }
    if any(token in lowered for token in _NETWORK):
        return {
            "text": "根因为网络链路抖动",
            "severity": "medium",
            "category": "network",
            "reasoning": ["丢包率升高", "延迟 P99 超标"],
            "confidence": 0.55,  # 低于 0.6 → 强制人工闸口
            "citations": ["okf:/runbook-network.md"],
        }
    return {
        "text": "证据不足，需人工定界",
        "severity": "low",
        "category": "unknown",
        "reason": "未命中任何确定性规则",
        "confidence": 0.3,
        "degraded": True,
    }
