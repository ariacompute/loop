"""确定性界面生成器（不依赖 LLM）。

把编排结果转成 A2UI Transport 消息流：先占位、再增量更新，seq 严格递增。
所有组件与属性均受 catalog 白名单约束，构造后即通过 schema 强校验。
"""

from __future__ import annotations

from typing import Any, Iterable

from .schema import A2UIComponent, A2UIMessage


class UiGenerator:
    def __init__(self) -> None:
        self._seq = 0

    @property
    def seq(self) -> int:
        return self._seq

    def reset(self) -> None:
        self._seq = 0

    def _next(self) -> int:
        self._seq += 1
        return self._seq

    def thinking(self, intent: str) -> A2UIMessage:
        subtitle = (intent or "开始处理").strip()[:240]
        return A2UIMessage(
            seq=self._next(),
            op="create",
            components=(
                A2UIComponent(
                    id="root",
                    kind="Card",
                    props={"title": "Loop 安全编排", "subtitle": subtitle, "tone": "info"},
                    children=("flow-status", "intent-input"),
                ),
                A2UIComponent(
                    id="flow-status",
                    kind="Text",
                    props={
                        "text": "正在建立隧道、校验令牌并委派专家智能体…",
                        "variant": "caption",
                        "tone": "info",
                    },
                ),
                A2UIComponent(
                    id="intent-input",
                    kind="Input",
                    props={
                        "label": "追加指令",
                        "placeholder": "例如：再采集一次指标",
                        "name": "intent",
                        "inputType": "text",
                    },
                ),
            ),
        )

    def result(
        self,
        intent: str,
        metrics: Iterable[dict[str, Any]],
        *,
        source: str = "specialist",
        note: str | None = None,
    ) -> list[A2UIMessage]:
        items = [_metric_line(item) for item in metrics]
        if note:
            items.append(note[:200])
        if not items:
            items = ["（无指标）"]

        summary = (
            f"已通过隧道与双门校验，由 {source} 返回 {len(items)} 条结果。"
            f"意图：{intent.strip()[:80] or '未命名'}"
        )
        messages = [
            A2UIMessage(
                seq=self._next(),
                op="update",
                components=(
                    A2UIComponent(
                        id="flow-status",
                        kind="Text",
                        props={"text": summary, "variant": "body", "tone": "success"},
                    ),
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                op="create",
                components=(
                    A2UIComponent(
                        id="metrics-card",
                        kind="Card",
                        props={"title": "资源指标", "subtitle": "经 MCP 只读工具返回", "tone": "neutral"},
                        children=("metrics-list", "refresh-btn"),
                    ),
                    A2UIComponent(
                        id="metrics-list",
                        kind="List",
                        props={"items": items, "ordered": False},
                    ),
                    A2UIComponent(
                        id="refresh-btn",
                        kind="Button",
                        props={"label": "重新采集", "action": "loop:refresh"},
                    ),
                ),
            ),
        ]
        return messages

    def denied(self, reason_code: str, message: str) -> A2UIMessage:
        return A2UIMessage(
            seq=self._next(),
            op="update",
            components=(
                A2UIComponent(
                    id="flow-status",
                    kind="Text",
                    props={
                        "text": f"请求被拒绝（{reason_code}）：{message}",
                        "variant": "body",
                        "tone": "danger",
                    },
                ),
            ),
        )


def _metric_line(item: dict[str, Any]) -> str:
    name = str(item.get("name", "unknown"))
    value = item.get("value", "-")
    unit = str(item.get("unit", "")).strip()
    suffix = f" {unit}" if unit else ""
    return f"{name} = {value}{suffix}"[:200]
