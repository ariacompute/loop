"""Minimal MCP resource endpoint (JSON-RPC 2.0 over HTTP).

Security constraints:
- Tools may only run after passing the two-gate check (Guard).
- An optional tunnel local token (X-Loop-Tunnel-Token) distinguishes "from the tunnel gateway"
  in a single-machine PoC.
- Tools are scope-graded: read is read-only, write requires mcp:write (not granted by default).
"""

from __future__ import annotations

import hmac
import json
import secrets
import threading
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Header, Request

from ..a2ui import mcp_tool_surface
from ..audit import AuditLog, redact
from ..errors import INTERNAL_ERROR, safe_exception_detail
from .guard import Guard

JSONRPC_INVALID_REQUEST = -32600
JSONRPC_METHOD_NOT_FOUND = -32601
JSONRPC_INVALID_PARAMS = -32602
JSONRPC_INTERNAL = -32603
JSONRPC_GUARD_DENIED = -32001

TOOLS: dict[str, dict[str, Any]] = {
    "loop.read_metrics": {
        "name": "loop.read_metrics",
        "description": "Read Loop demo service memory and latency metrics (read-only)",
        "scope": "mcp:read",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "loop.write_note": {
        "name": "loop.write_note",
        "description": "Write an ops note (requires mcp:write, not granted by default)",
        "scope": "mcp:write",
        "inputSchema": {
            "type": "object",
            "properties": {"note": {"type": "string", "maxLength": 280}},
            "required": ["note"],
            "additionalProperties": False,
        },
    },
}

_NOTES: list[dict[str, str]] = []
_NOTES_LOCK = threading.Lock()


def public_tool(descriptor: dict[str, Any]) -> dict[str, Any]:
    """Client-visible tool schema; the internal `scope` is never advertised."""
    return {key: value for key, value in descriptor.items() if key != "scope"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": error}


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    prefix = "Bearer "
    if authorization.startswith(prefix):
        return authorization[len(prefix) :].strip() or None
    return authorization.strip() or None


def _same(secret: str, provided: str | None) -> bool:
    if not provided:
        return False
    return hmac.compare_digest(secret, provided)


def _execute(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "loop.read_metrics":
        return {
            "service": "loop-mcp",
            "generated_at": _now(),
            "metrics": [
                {"name": "tunnel_rtt_ms", "value": 12.4, "unit": "ms"},
                {"name": "guard_latency_us", "value": 86, "unit": "us"},
                {"name": "active_sessions", "value": 1, "unit": "count"},
            ],
            "a2uiMessages": mcp_tool_surface(
                "loop.read_metrics", "A2UI 1.0 payload delivered through the MCP catalog"
            ),
        }
    if name == "loop.write_note":
        note = str(arguments.get("note", "")).strip()
        if not note:
            raise ValueError("note must not be empty")
        if len(note) > 280:
            raise ValueError("note exceeds 280 characters")
        with _NOTES_LOCK:
            _NOTES.append({"note": note, "at": _now()})
            total = len(_NOTES)
        return {"accepted": True, "total_notes": total}

    raise ValueError(f"Unknown tool {name}")


def create_router(
    guard: Guard,
    *,
    audit: AuditLog | None = None,
    tunnel_token: str | None = None,
) -> APIRouter:
    router = APIRouter()

    @router.get("/mcp/health")
    async def mcp_health() -> dict[str, Any]:
        return {"ok": True, "tools": sorted(TOOLS), "allowed_peers": len(guard.allowed_peers)}

    @router.post("/mcp")
    async def mcp_rpc(
        request: Request,
        authorization: str | None = Header(default=None),
        x_loop_peer_key: str | None = Header(default=None),
        x_loop_tunnel_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        try:
            body = await request.json()
        except Exception:
            return _error(None, JSONRPC_INVALID_REQUEST, "Request body is not valid JSON")

        if not isinstance(body, dict):
            return _error(None, JSONRPC_INVALID_REQUEST, "Only single JSON-RPC requests are supported")

        req_id = body.get("id")
        method = body.get("method")
        params = body.get("params") or {}

        if method not in {"tools/list", "tools/call"}:
            return _error(req_id, JSONRPC_METHOD_NOT_FOUND, f"Unknown method: {method}")

        # Tunnel-origin check (extra network gate for single-machine PoC)
        if tunnel_token and not _same(tunnel_token, x_loop_tunnel_token):
            if audit is not None:
                audit.record(
                    layer="network",
                    action="tunnel_auth",
                    decision="deny",
                    subject=redact(x_loop_peer_key, "peer"),
                    reason_code="PEER_NOT_ALLOWED",
                    detail={"gate": "tunnel_token"},
                )
            return _error(
                req_id,
                JSONRPC_GUARD_DENIED,
                "Untrusted tunnel origin",
                {"reason_code": "PEER_NOT_ALLOWED", "network_gate": False},
            )

        name = params.get("name")
        if method == "tools/call" and name not in TOOLS:
            return _error(req_id, JSONRPC_INVALID_PARAMS, f"Unknown tool: {name}")

        # Discovery is also a resource access: it must pass the same dual gate.
        required_scope = "mcp:read" if method == "tools/list" else TOOLS[name]["scope"]
        token = _extract_bearer(authorization)
        result = await guard.verify_request(x_loop_peer_key, token, required_scope)
        if not result.allowed:
            return _error(req_id, JSONRPC_GUARD_DENIED, "Two-gate check failed", result.to_dict())

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": [public_tool(item) for item in TOOLS.values()]},
            }

        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _error(req_id, JSONRPC_INVALID_PARAMS, "arguments must be an object")

        try:
            payload = _execute(name, arguments)
        except ValueError as exc:
            return _error(req_id, JSONRPC_INVALID_PARAMS, str(exc))
        except Exception as exc:  # pragma: no cover - fallback
            if audit is not None:
                audit.record(
                    layer="mcp",
                    action="tool_execute",
                    decision="deny",
                    subject=result.peer,
                    reason_code=INTERNAL_ERROR,
                    detail={
                        "tool": name,
                        "error": safe_exception_detail(exc, "unexpected error"),
                    },
                )
            return _error(req_id, JSONRPC_INTERNAL, "Tool execution failed")

        if audit is not None:
            audit.record(
                layer="mcp",
                action="tool_execute",
                decision="allow",
                subject=result.peer,
                reason_code="OK",
                detail={"tool": name, "subject": result.subject},
            )

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [
                    {"type": "text", "text": json.dumps(payload, ensure_ascii=False)}
                ],
                "structuredContent": payload,
                "isError": False,
            },
        }

    return router


def new_tunnel_token() -> str:
    return secrets.token_urlsafe(24)
