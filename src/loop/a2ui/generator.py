"""Deterministic UI generator for the A2UI v0.9 loop profile (no LLM dependency).

Emits a sequence of validated envelope messages: createSurface -> updateDataModel
-> updateComponents. All components and properties are constrained by the
catalog and pass strict validation at construction time.
"""

from __future__ import annotations

from typing import Any, Iterable

from .schema import (
    A2UIComponent,
    A2UIMessage,
    CreateSurface,
    DeleteSurface,
    UpdateComponents,
    UpdateDataModel,
)

MAIN_SURFACE = "main"
INSIGHT_SURFACE = "insights"
CATALOG_ID = "https://a2ui.org/specification/v0_9/catalogs/basic/catalog.json"


def _comp(id: str, component: str, **props: Any) -> A2UIComponent:
    return A2UIComponent(id=id, component=component, **props)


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

    def thinking(self, intent: str) -> list[A2UIMessage]:
        """Open the main surface with a thinking card and bound intent input."""
        subtitle = (intent or "Processing started").strip()[:240]
        return [
            A2UIMessage(
                seq=self._next(),
                createSurface=CreateSurface(
                    surfaceId=MAIN_SURFACE, catalogId=CATALOG_ID, sendDataModel=True
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                updateDataModel=UpdateDataModel(
                    surfaceId=MAIN_SURFACE,
                    path="/workflow",
                    value={"intent": subtitle, "phase": "thinking", "showBadge": False},
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                updateComponents=UpdateComponents(
                    surfaceId=MAIN_SURFACE,
                    components=(
                        _comp(
                            "root",
                            "Card",
                            title="Loop Security Orchestration",
                            subtitle=subtitle,
                            tone="info",
                            children=("flow-status", "intent-input", "phase-badge"),
                        ),
                        _comp(
                            "flow-status",
                            "Text",
                            text="Establishing tunnel, verifying token and delegating to specialist agent…",
                            variant="caption",
                            tone="info",
                        ),
                        _comp(
                            "intent-input",
                            "TextField",
                            label="Append instruction",
                            placeholder="e.g. collect metrics again",
                            value={"path": "/workflow/intent"},
                            name="intent",
                            inputType="text",
                        ),
                        _comp(
                            "phase-badge",
                            "Badge",
                            text={"path": "/workflow/phase"},
                            tone="info",
                            visible={"path": "/workflow/showBadge"},
                        ),
                    ),
                ),
            ),
        ]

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

        rows = [
            {
                "name": str(item.get("name", "unknown"))[:64],
                "value": str(item.get("value", "-"))[:64],
                "unit": str(item.get("unit", ""))[:32],
            }
            for item in metrics
        ]
        summary = (
            f"Passed tunnel and two-gate checks; {source} returned {len(items)} results. "
            f"Intent: {intent.strip()[:80] or 'unnamed'}"
        )

        return [
            A2UIMessage(
                seq=self._next(),
                updateDataModel=UpdateDataModel(
                    surfaceId=MAIN_SURFACE,
                    path="/metrics",
                    value=rows[:50],
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                updateDataModel=UpdateDataModel(
                    surfaceId=MAIN_SURFACE,
                    path="/workflow",
                    value={"intent": intent[:240], "phase": "complete", "showBadge": True},
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                updateComponents=UpdateComponents(
                    surfaceId=MAIN_SURFACE,
                    components=(
                        _comp(
                            "flow-status",
                            "Text",
                            text=summary,
                            variant="body",
                            tone="success",
                        ),
                        _comp(
                            "metrics-card",
                            "Card",
                            title="Resource metrics",
                            subtitle="Returned by the read-only MCP tool",
                            tone="neutral",
                            children=(
                                "metrics-list",
                                "metrics-table",
                                "status-badge",
                                "progress-bar",
                                "refresh-btn",
                                "metrics-tabs",
                            ),
                        ),
                        _comp("metrics-list", "List", items=items, ordered=False),
                        _comp(
                            "metrics-table",
                            "Table",
                            columns=(
                                {"key": "name", "label": "Metric"},
                                {"key": "value", "label": "Value"},
                                {"key": "unit", "label": "Unit"},
                            ),
                            rows={"path": "/metrics"},
                            caption="Live data model binding from /metrics",
                            tone="info",
                        ),
                        _comp("status-badge", "Badge", text="READ ONLY", tone="success"),
                        _comp(
                            "progress-bar",
                            "Progress",
                            label="Two-gate verification",
                            value={"path": "/progress/value"},
                            max=100,
                            tone="success",
                        ),
                        _comp(
                            "refresh-btn",
                            "Button",
                            label="Collect again",
                            action="loop:refresh",
                        ),
                        _comp(
                            "metrics-tabs",
                            "Tabs",
                            tabs=(
                                {"id": "tab-data", "label": "Data", "content": "metrics-table"},
                                {"id": "tab-raw", "label": "Raw", "content": "metrics-list"},
                            ),
                            active="tab-data",
                            tone="neutral",
                        ),
                    ),
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                updateDataModel=UpdateDataModel(
                    surfaceId=MAIN_SURFACE, path="/progress/value", value=100
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                createSurface=CreateSurface(
                    surfaceId=INSIGHT_SURFACE, catalogId=CATALOG_ID, sendDataModel=True
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                updateDataModel=UpdateDataModel(
                    surfaceId=INSIGHT_SURFACE,
                    path="/insight",
                    value={"source": source, "count": len(items), "summary": summary[:240]},
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                updateComponents=UpdateComponents(
                    surfaceId=INSIGHT_SURFACE,
                    components=(
                        _comp(
                            "insight-card",
                            "Card",
                            title="Delegation insights",
                            subtitle="Second surface, isolated data model",
                            tone="info",
                            children=("insight-source", "insight-summary", "insight-divider"),
                        ),
                        _comp(
                            "insight-source",
                            "Text",
                            text={"path": "/insight/source"},
                            variant="heading",
                            tone="info",
                        ),
                        _comp(
                            "insight-summary",
                            "Text",
                            text={"path": "/insight/summary"},
                            variant="caption",
                            tone="neutral",
                        ),
                        _comp("insight-divider", "Divider", tone="neutral"),
                    ),
                ),
            ),
        ]

    def denied(self, reason_code: str, message: str) -> list[A2UIMessage]:
        return [
            A2UIMessage(
                seq=self._next(),
                updateDataModel=UpdateDataModel(
                    surfaceId=MAIN_SURFACE,
                    path="/workflow",
                    value={"intent": "", "phase": "denied", "showBadge": True},
                ),
            ),
            A2UIMessage(
                seq=self._next(),
                updateComponents=UpdateComponents(
                    surfaceId=MAIN_SURFACE,
                    components=(
                        _comp(
                            "flow-status",
                            "Text",
                            text=f"Request denied ({reason_code}): {message}",
                            variant="body",
                            tone="danger",
                        ),
                    ),
                ),
            ),
        ]

    def close(self, surface_id: str = INSIGHT_SURFACE) -> A2UIMessage:
        return A2UIMessage(
            seq=self._next(), deleteSurface=DeleteSurface(surfaceId=surface_id)
        )


def _metric_line(item: dict[str, Any]) -> str:
    name = str(item.get("name", "unknown"))
    value = item.get("value", "-")
    unit = str(item.get("unit", "")).strip()
    suffix = f" {unit}" if unit else ""
    return f"{name} = {value}{suffix}"[:200]
