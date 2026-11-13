"""Deterministic UI generator (no LLM dependency).

Converts orchestration results into an A2UI Transport message stream: placeholder first, then
incremental updates, with strictly increasing seq. All components and properties are constrained
by the catalog allow-list, and pass schema strict validation right after construction.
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
        subtitle = (intent or "Processing started").strip()[:240]
        return A2UIMessage(
            seq=self._next(),
            op="create",
            components=(
                A2UIComponent(
                    id="root",
                    kind="Card",
                    props={"title": "Loop Security Orchestration", "subtitle": subtitle, "tone": "info"},
                    children=("flow-status", "intent-input"),
                ),
                A2UIComponent(
                    id="flow-status",
                    kind="Text",
                    props={
                        "text": "Establishing tunnel, verifying token and delegating to specialist agent…",
                        "variant": "caption",
                        "tone": "info",
                    },
                ),
                A2UIComponent(
                    id="intent-input",
                    kind="Input",
                    props={
                        "label": "Append instruction",
                        "placeholder": "e.g. collect metrics again",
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
            items = ["(no metrics)"]

        summary = (
            f"Passed tunnel and two-gate checks; {source} returned {len(items)} results. "
            f"Intent: {intent.strip()[:80] or 'unnamed'}"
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
                        props={"title": "Resource metrics", "subtitle": "Returned by the read-only MCP tool", "tone": "neutral"},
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
                        props={"label": "Collect again", "action": "loop:refresh"},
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
                        "text": f"Request denied ({reason_code}): {message}",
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
