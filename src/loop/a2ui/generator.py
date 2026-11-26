"""Deterministic A2UI 1.0 UI generator built on the official Python SDK."""

from __future__ import annotations

from typing import Any, Iterable

from a2ui.builder.core import flatten_component_tree
from a2ui.builder.v1_0 import (
    Action,
    Button,
    Card,
    Column,
    DataBinding,
    Divider,
    FunctionCall,
    List,
    TabItem,
    Tabs,
    Text,
    TextField,
)

from .catalog import BASIC_CATALOG_ID, PROTOCOL_VERSION

MAIN_SURFACE = "main"
INSIGHT_SURFACE = "insights"


def _components(root: Any) -> list[dict[str, Any]]:
    return list(flatten_component_tree(root))


def _bound_list(
    list_id: str, data_path: str, key: str, length: int
) -> Any:
    """Static list of bound Texts; every node stays reachable under strict validation."""
    return List(
        id=list_id,
        children=[
            Text(
                id=f"{list_id}_item_{index}",
                text=DataBinding(path=f"{data_path}/{index}/{key}"),
                variant="body",
            )
            for index in range(length)
        ],
    )


def _create_surface(
    surface_id: str, *, root: Any, data_model: dict[str, Any]
) -> dict[str, Any]:
    return {
        "version": PROTOCOL_VERSION,
        "createSurface": {
            "surfaceId": surface_id,
            "catalogId": BASIC_CATALOG_ID,
            "sendDataModel": True,
            "dataModel": data_model,
            "components": _components(root),
        },
    }


def _update_components(surface_id: str, root: Any) -> dict[str, Any]:
    return {
        "version": PROTOCOL_VERSION,
        "updateComponents": {
            "surfaceId": surface_id,
            "components": _components(root),
        },
    }


def _update_data(surface_id: str, path: str, value: Any) -> dict[str, Any]:
    return {
        "version": PROTOCOL_VERSION,
        "updateDataModel": {"surfaceId": surface_id, "path": path, "value": value},
    }


def thinking(intent: str) -> list[dict[str, Any]]:
    subtitle = (intent or "Processing started").strip()[:240]
    root = Card(
        id="root",
        child=Column(
            children=[
                Text(id="flow_status", text="Establishing tunnel, verifying token and delegating to specialist agent…", variant="caption"),
                Text(
                    id="flow_intent",
                    text=FunctionCall(
                        call="formatString", args={"value": DataBinding(path="/workflow/intent")}
                    ),
                    variant="body",
                ),
                TextField(
                    id="intent_input",
                    label="Append instruction",
                    placeholder="e.g. collect metrics again",
                    value=DataBinding(path="/workflow/intent"),
                ),
            ]
        ),
    )
    return [
        _create_surface(
            MAIN_SURFACE,
            root=root,
            data_model={"workflow": {"intent": subtitle, "phase": "thinking"}},
        )
    ]


def result(
    intent: str,
    metrics: Iterable[dict[str, Any]],
    *,
    source: str = "specialist",
    note: str | None = None,
) -> list[dict[str, Any]]:
    rows = list(metrics)[:50]
    lines = [f"{item.get('name', 'unknown')} = {item.get('value', '-')} {item.get('unit', '')}".strip() for item in rows]
    if note:
        lines.append(note[:200])
    if not lines:
        lines = ["(no metrics)"]
    summary = (
        f"Passed tunnel and two-gate checks; {source} returned {len(rows)} results. "
        f"Intent: {(intent or '').strip()[:80] or 'unnamed'}"
    )

    main_root = Card(
        id="root",
        child=Column(
            children=[
                Text(
                    id="flow_status",
                    text=FunctionCall(
                        call="formatString", args={"value": DataBinding(path="/workflow/summary")}
                    ),
                    variant="body",
                ),
                Text(
                    id="flow_intent",
                    text=FunctionCall(
                        call="formatString", args={"value": DataBinding(path="/workflow/intent")}
                    ),
                    variant="body",
                ),
                TextField(
                    id="intent_input",
                    label="Append instruction",
                    placeholder="e.g. collect metrics again",
                    value=DataBinding(path="/workflow/intent"),
                ),
                _bound_list("metrics_list", "/metrics/lines", "line", len(lines)),
                Tabs(
                    id="metrics_tabs",
                    tabs=[
                        TabItem(title="Data", child=Text(id="tab_data_text", text=DataBinding(path="/workflow/summary"))),
                        TabItem(title="Raw", child=Text(id="tab_raw_text", text="READ ONLY")),
                    ],
                ),
                Text(id="progress_label", text="Two-gate verification", variant="caption"),
                Button(
                    id="refresh_btn",
                    child=Text(text="Collect again"),
                    action=Action(event={"name": "loop:refresh"}),
                ),
            ]
        ),
    )
    insight_root = Card(
        id="root",
        child=Column(
            children=[
                Text(id="insight_source", text=FunctionCall(call="formatString", args={"value": DataBinding(path="/insight/source")}), variant="body"),
                Text(id="insight_summary", text=FunctionCall(call="formatString", args={"value": DataBinding(path="/insight/summary")}), variant="caption"),
                Divider(id="insight_divider"),
            ]
        ),
    )
    return [
        _update_data(
            MAIN_SURFACE,
            "/workflow",
            {"intent": (intent or "")[:240], "phase": "complete", "summary": summary},
        ),
        _update_data(MAIN_SURFACE, "/metrics", {"lines": [{"line": item} for item in lines]}),
        _update_components(MAIN_SURFACE, main_root),
        _create_surface(
            INSIGHT_SURFACE,
            root=insight_root,
            data_model={
                "insight": {"source": source, "summary": summary[:240]},
            },
        ),
    ]


def denied(reason_code: str, message: str) -> list[dict[str, Any]]:
    root = Card(
        id="root",
        child=Column(
            children=[
                Text(
                    id="flow_status",
                    text=f"Request denied ({reason_code}): {message}",
                    variant="body",
                ),
                Text(
                    id="flow_intent",
                    text=FunctionCall(
                        call="formatString", args={"value": DataBinding(path="/workflow/intent")}
                    ),
                    variant="body",
                ),
                TextField(
                    id="intent_input",
                    label="Append instruction",
                    placeholder="e.g. collect metrics again",
                    value=DataBinding(path="/workflow/intent"),
                ),
            ]
        ),
    )
    # Replace the surface instead of patching only its root: an updateComponents
    # call would leave components from result()/thinking() orphaned and strict
    # validation would reject the unreachable nodes.
    return [
        close(MAIN_SURFACE)[0],
        _create_surface(
            MAIN_SURFACE,
            root=root,
            data_model={"workflow": {"intent": message[:240], "phase": "denied"}},
        ),
    ]


def close(surface_id: str = INSIGHT_SURFACE) -> list[dict[str, Any]]:
    return [{"version": PROTOCOL_VERSION, "deleteSurface": {"surfaceId": surface_id}}]


def mcp_tool_surface(name: str, summary: str) -> list[dict[str, Any]]:
    """A2UI messages embedded in an MCP tool result for the A2UI MCP catalog."""
    root = Card(
        id="root",
        child=Column(
            children=[
                Text(
                    id="mcp_tool_name",
                    text=FunctionCall(
                        call="formatString", args={"value": DataBinding(path="/tool/name")}
                    ),
                    variant="body",
                ),
                Text(id="mcp_tool_summary", text=summary[:240], variant="caption"),
            ]
        ),
    )
    return [
        _create_surface(
            "mcp-tool",
            root=root,
            data_model={"tool": {"name": name}},
        )
    ]


def four_element(answer: Any) -> list[dict[str, Any]]:
    """Render the four-element envelope onto an A2UI surface using official components.

    Conclusion / reasoning chain / evidence / confidence are text nodes only —
    no HTML, no eval — so the rendering stays inside the host boundary.
    """
    data = answer.to_dict() if hasattr(answer, "to_dict") else dict(answer)
    degraded = bool(data.get("degraded", False))
    generated = bool(data.get("generated", True))
    badge = "AI 生成" if generated else "人工"
    if degraded:
        badge += " · 降级"

    root = Card(
        id="root",
        child=Column(
            children=[
                Text(id="fe_badge", text=badge, variant="caption"),
                Text(
                    id="fe_conclusion",
                    text=FunctionCall(
                        call="formatString", args={"value": DataBinding(path="/answer/conclusion/text")}
                    ),
                    variant="body",
                ),
                Text(
                    id="fe_confidence",
                    text=FunctionCall(
                        call="formatString", args={"value": DataBinding(path="/answer/confidence")}
                    ),
                    variant="caption",
                ),
                Divider(id="fe_divider"),
                _bound_list(
                    "fe_reasoning_list",
                    "/answer/reasoning_chain",
                    "claim",
                    len(data.get("reasoning_chain") or []),
                ),
                _bound_list(
                    "fe_evidence_list",
                    "/answer/evidence",
                    "ref",
                    len(data.get("evidence") or []),
                ),
            ]
        ),
    )
    return [_create_surface("answer", root=root, data_model={"answer": data})]
