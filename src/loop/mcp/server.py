"""最小 MCP 资源端点（JSON-RPC 2.0 over HTTP）。

安全约束：
- 必须经双门校验（Guard）后才可执行工具。
- 可选隧道本地令牌（X-Loop-Tunnel-Token）用于单机 PoC 中区分「来自隧道网关」。
- 工具按 scope 分级：读只读、写需 mcp:write（默认不授予）。
"""

from __future__ import annotations

import hmac
import json
import secrets
import threading
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Header, Request

from ..audit import AuditLog, redact
from .guard import Guard

JSONRPC_INVALID_REQUEST = -32600
JSONRPC_METHOD_NOT_FOUND = -32601
JSONRPC_INVALID_PARAMS = -32602
JSONRPC_INTERNAL = -32603
JSONRPC_GUARD_DENIED = -32001

TOOLS: dict[str, dict[str, Any]] = {
    "loop.read_metrics": {
        "name": "loop.read_metrics",
        "description": "读取 Loop 演示服务的内存与延迟指标（只读）",
        "scope": "mcp:read",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "loop.write_note": {
        "name": "loop.write_note",
        "description": "写入一条运维备注（需要 mcp:write，默认不授予）",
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
        }
    if name == "loop.write_note":
        note = str(arguments.get("note", "")).strip()
        if not note:
            raise ValueError("note 不能为空")
        if len(note) > 280:
            raise ValueError("note 超过 280 字符")
        with _NOTES_LOCK:
            _NOTES.append({"note": note, "at": _now()})
            total = len(_NOTES)
        return {"accepted": True, "total_notes": total}

    raise ValueError(f"未知工具 {name}")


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
            return _error(None, JSONRPC_INVALID_REQUEST, "请求体不是合法 JSON")

        if not isinstance(body, dict):
            return _error(None, JSONRPC_INVALID_REQUEST, "仅支持单条 JSON-RPC 请求")

        req_id = body.get("id")
        method = body.get("method")
        params = body.get("params") or {}

        if method not in {"tools/list", "tools/call"}:
            return _error(req_id, JSONRPC_METHOD_NOT_FOUND, f"未知方法：{method}")

        # 隧道来源校验（单机 PoC 的额外网络门）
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
                "隧道来源不可信",
                {"reason_code": "PEER_NOT_ALLOWED", "network_gate": False},
            )

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": list(TOOLS.values())}}

        name = params.get("name")
        if name not in TOOLS:
            return _error(req_id, JSONRPC_INVALID_PARAMS, f"未知工具：{name}")

        required_scope = TOOLS[name]["scope"]
        token = _extract_bearer(authorization)
        result = await guard.verify_request(x_loop_peer_key, token, required_scope)
        if not result.allowed:
            return _error(req_id, JSONRPC_GUARD_DENIED, "双门校验未通过", result.to_dict())

        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _error(req_id, JSONRPC_INVALID_PARAMS, "arguments 必须是对象")

        try:
            payload = _execute(name, arguments)
        except ValueError as exc:
            return _error(req_id, JSONRPC_INVALID_PARAMS, str(exc))
        except Exception as exc:  # pragma: no cover - 兜底
            if audit is not None:
                audit.record(
                    layer="mcp",
                    action="tool_execute",
                    decision="deny",
                    subject=result.peer,
                    reason_code="INTERNAL_ERROR",
                    detail={"tool": name, "error": exc.__class__.__name__},
                )
            return _error(req_id, JSONRPC_INTERNAL, "工具执行失败")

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
