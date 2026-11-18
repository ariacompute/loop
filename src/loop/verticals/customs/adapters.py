"""INT-01~04: 外部系统 mock 适配器（未配置即 mock，无外联）。"""

from __future__ import annotations

KINDS: tuple[str, ...] = ("monitor", "ticket", "notify", "compute")


def mock_payload(kind: str, intent: str) -> dict[str, object]:
    """Deterministic mock response; never reads env values or opens sockets."""
    if kind not in KINDS:
        return {"ok": False, "reason_code": "ADAPTER_UNKNOWN"}
    return {"ok": True, "kind": kind, "echo": intent[:120], "provider": "mock"}
