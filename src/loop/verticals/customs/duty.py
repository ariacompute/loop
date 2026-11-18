"""F0-02: 值班组 / 轮值规则（领域语义）。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DutyGroup:
    name: str
    members: tuple[str, ...]
    shift_hours: int = 8

    def oncall(self, seed: int = 0) -> str:
        """轮值：按 seed 取模选出当前值班人（纯函数，无外部状态）。"""
        if not self.members:
            return ""
        return self.members[seed % len(self.members)]
