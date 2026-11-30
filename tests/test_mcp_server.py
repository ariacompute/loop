"""MCP resource endpoint edge cases and tool execution."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from loop.audit import redact
from loop.mcp import create_router, new_tunnel_token
from loop.mcp.guard import Guard
from loop.mcp.server import (
    _execute,
    _extract_bearer,
    _same,
)


def test_tool_execute_read_and_write() -> None:
    read = _execute("loop.read_metrics", {})
    assert read["service"] == "loop-mcp"
    note = _execute("loop.write_note", {"note": "hello world"})
    assert note["accepted"] is True

    with pytest.raises(ValueError):
        _execute("loop.write_note", {"note": ""})
    with pytest.raises(ValueError):
        _execute("loop.write_note", {"note": "x" * 281})
    with pytest.raises(ValueError):
        _execute("loop.unknown_tool", {})


def test_extract_bearer_and_same() -> None:
    assert _extract_bearer(None) is None
    assert _extract_bearer("Bearer abc") == "abc"
    assert _extract_bearer("Bearer   ") is None
    assert _extract_bearer("rawtoken") == "rawtoken"
    assert _same("secret", "secret") is True
    assert _same("secret", None) is False
    assert _same("a", "b") is False


def test_new_tunnel_token() -> None:
    assert new_tunnel_token()
    assert new_tunnel_token() != new_tunnel_token()


def _router(runtime, tunnel_token=None):
    token = tunnel_token or new_tunnel_token()
    audit = runtime.audit
    guard = Guard(runtime.verifier, allowed_peers=[runtime.settings.agent_peer_key], audit=audit)
    return create_router(guard, audit=audit, tunnel_token=token), token


def test_health_and_tools_list(runtime) -> None:
    router, token = _router(runtime)
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    health = client.get("/mcp/health").json()
    assert health["ok"] is True
    assert "loop.read_metrics" in health["tools"]

    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    resp = client.post("/mcp", json=body, headers={"X-Loop-Tunnel-Token": "wrong"})
    # tunnel token mismatch blocks before tools/list response
    assert resp.json()["error"]["data"]["reason_code"] == "PEER_NOT_ALLOWED"


def test_tools_list_with_valid_tunnel(runtime, monkeypatch) -> None:
    token = new_tunnel_token()
    router, _ = _router(runtime, tunnel_token=token)
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    denied = client.post("/mcp", json=body, headers={"X-Loop-Tunnel-Token": token})
    assert denied.json()["error"]["data"]["reason_code"] == "NO_PEER"

    issued = runtime.dev_provider.issue(scopes=("mcp:read",))
    headers = {
        "X-Loop-Tunnel-Token": token,
        "X-Loop-Peer-Key": runtime.settings.agent_peer_key,
        "Authorization": f"Bearer {issued['access_token']}",
    }
    resp = client.post("/mcp", json=body, headers=headers)
    tools = resp.json()["result"]["tools"]
    assert tools[0]["name"] == "loop.read_metrics"
    assert all("scope" not in tool for tool in tools)

    call = {
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "loop.read_metrics", "arguments": {}},
    }
    assert client.post("/mcp", json=call, headers=headers).status_code == 200
    executed = [event for event in runtime.audit.recent() if event.action == "tool_execute"]
    assert executed
    assert all(
        event.to_dict()["detail"]["subject"] == redact(issued["payload"]["sub"], "subject")
        for event in executed
    )

    from loop.mcp import server as mcp_server

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(mcp_server, "_execute", boom)
    failed = client.post("/mcp", json=call, headers=headers).json()
    assert failed["error"]["code"] == mcp_server.JSONRPC_INTERNAL
    internal_events = [
        event for event in runtime.audit.recent() if event.reason_code == mcp_server.INTERNAL_ERROR
    ]
    assert internal_events[-1].to_dict()["detail"]["error"] == "unexpected error"


def test_router_without_audit_keeps_gate_and_tool_paths(runtime) -> None:
    from fastapi import FastAPI

    token = new_tunnel_token()
    guard = Guard(runtime.verifier, allowed_peers=[runtime.settings.agent_peer_key], audit=None)
    app = FastAPI()
    app.include_router(create_router(guard, audit=None, tunnel_token=token))
    client = TestClient(app)

    list_body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    denied = client.post("/mcp", json=list_body, headers={"X-Loop-Tunnel-Token": "wrong"})
    assert denied.json()["error"]["data"]["reason_code"] == "PEER_NOT_ALLOWED"

    issued = runtime.dev_provider.issue(scopes=("mcp:read",))
    call_body = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "loop.read_metrics", "arguments": {}},
    }
    allowed = client.post(
        "/mcp",
        json=call_body,
        headers={
            "X-Loop-Tunnel-Token": token,
            "X-Loop-Peer-Key": runtime.settings.agent_peer_key,
            "Authorization": f"Bearer {issued['access_token']}",
        },
    )
    assert allowed.json()["result"]["structuredContent"]["service"] == "loop-mcp"


def test_request_shape_errors(runtime) -> None:
    router, token = _router(runtime, tunnel_token=new_tunnel_token())
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    issued = runtime.dev_provider.issue(scopes=("mcp:read",))
    base_headers = {
        "X-Loop-Tunnel-Token": token,
        "X-Loop-Peer-Key": runtime.settings.agent_peer_key,
        "Authorization": f"Bearer {issued['access_token']}",
    }

    # not JSON dict
    r = client.post(
        "/mcp", content=b"notjson", headers={"content-type": "application/json", **base_headers}
    )
    assert r.json()["error"]["code"] == -32600

    # body not a dict
    r = client.post("/mcp", json=[1, 2, 3], headers=base_headers)
    assert r.json()["error"]["code"] == -32600

    # unknown method
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "bogus"})
    assert r.json()["error"]["code"] == -32601

    # unknown tool name
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "nope", "arguments": {}}}
    r = client.post("/mcp", json=body, headers=base_headers)
    assert r.json()["error"]["code"] == -32602

    # arguments not dict
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "loop.read_metrics", "arguments": "x"}}
    r = client.post("/mcp", json=body, headers=base_headers)
    assert r.json()["error"]["code"] == -32602


def test_execute_value_error_reported(runtime) -> None:
    token = new_tunnel_token()
    router, _ = _router(runtime, tunnel_token=token)
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    issued = runtime.dev_provider.issue(scopes=("mcp:write",))
    body = {
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "loop.write_note", "arguments": {"note": ""}},
    }
    r = client.post(
        "/mcp", json=body,
        headers={
            "X-Loop-Tunnel-Token": token,
            "X-Loop-Peer-Key": runtime.settings.agent_peer_key,
            "Authorization": f"Bearer {issued['access_token']}",
        },
    )
    assert r.json()["error"]["code"] == -32602
