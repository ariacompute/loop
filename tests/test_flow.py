"""End-to-end chain in-process: auth -> A2A -> two gates -> A2UI 1.0 -> AG-UI events."""

from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from loop.a2a import AgentCard, Orchestrator, SpecialistAgent
from loop.agui.events import A2UI_EVENT, AguiEventAdapter
from loop.app import create_api_app, create_mcp_app


async def _run(runtime, intent: str, token: str, peer: str, card=None):
    mcp_app = create_mcp_app(runtime)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=mcp_app), base_url="http://mcp")
    specialist = SpecialistAgent(
        runtime.specialist_card,
        mcp_url="http://mcp/mcp",
        peer_key=peer,
        tunnel_token=runtime.tunnel_token,
        http_client=client,
    )
    orchestrator = Orchestrator(
        runtime.orchestrator_card, specialist, card or runtime.specialist_card, runtime.audit
    )
    events: list[object] = []

    async def emit(event: object) -> None:
        events.append(event)

    adapter = AguiEventAdapter(thread_id="t", run_id="r", emit=emit)
    try:
        result = await orchestrator.handle(
            intent=intent, token=token, peer_key=peer, events=adapter
        )
    finally:
        await client.aclose()
    return result, events


def _a2ui_messages(events) -> list[dict]:
    messages: list[dict] = []
    for event in events:
        if getattr(event, "name", None) == A2UI_EVENT:
            value = getattr(event, "value", None) or {}
            messages.extend(value.get("messages", []))
    return messages


async def test_full_flow_success(runtime, issued) -> None:
    peer = runtime.settings.agent_peer_key
    result, events = await _run(runtime, "Collect one resource metric", issued["access_token"], peer)
    assert result["ok"] is True
    messages = _a2ui_messages(events)
    blob = json.dumps(messages, ensure_ascii=False, separators=(",", ":"))
    assert '"version":"1.0"' in blob
    assert "main" in blob and "insights" in blob
    assert "tunnel_rtt_ms" in blob
    assert any(getattr(event, "type").value == "TOOL_CALL_RESULT" for event in events)


async def test_write_requires_scope(runtime, issued) -> None:
    peer = runtime.settings.agent_peer_key
    result, events = await _run(runtime, "Write an ops note", issued["access_token"], peer)
    assert result["ok"] is False
    assert result["reason_code"] == "SCOPE_DENIED"
    assert "SCOPE_DENIED" in json.dumps(_a2ui_messages(events))


async def test_revoked_token_blocks_resources(runtime, issued) -> None:
    runtime.verifier.revoke(issued["jti"])
    result, _ = await _run(
        runtime,
        "Collect one resource metric",
        issued["access_token"],
        runtime.settings.agent_peer_key,
    )
    assert result["ok"] is False
    assert result["reason_code"] == "TOKEN_REVOKED"


async def test_peer_removed_blocks_resources(runtime, issued) -> None:
    peer = runtime.settings.agent_peer_key
    runtime.remove_peer(peer)
    result, _ = await _run(runtime, "Collect one resource metric", issued["access_token"], peer)
    assert result["ok"] is False
    assert result["reason_code"] == "PEER_NOT_ALLOWED"


async def test_write_note_succeeds_with_scope(runtime) -> None:
    issued = runtime.dev_provider.issue(scopes=("mcp:read", "mcp:write"))
    result, events = await _run(
        runtime, "Write an ops note", issued["access_token"], runtime.settings.agent_peer_key
    )
    assert result["ok"] is True
    assert "Note written" in json.dumps(_a2ui_messages(events))


async def test_capability_must_be_declared(runtime, issued) -> None:
    empty_card = AgentCard(name="empty", description="no skills", endpoint="loop://empty")
    result, events = await _run(
        runtime,
        "Collect one resource metric",
        issued["access_token"],
        runtime.settings.agent_peer_key,
        empty_card,
    )
    assert result["ok"] is False
    assert result["reason_code"] == "CAPABILITY_DENIED"
    assert "CAPABILITY_DENIED" in json.dumps(_a2ui_messages(events))


def test_api_health_and_dev_login(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    health = client.get("/healthz").json()
    assert health["layers"]["a2ui"]["ok"] is True
    assert health["layers"]["mcp"]["ok"] is True
    login = client.get("/login", follow_redirects=False)
    assert login.status_code == 303
    status = client.get("/api/status").json()
    assert status["auth"]["authenticated"] is True
    assert status["network"]["allowed_peers"] >= 1


def test_mcp_endpoint_enforces_dual_gate(runtime, issued) -> None:
    client = TestClient(create_mcp_app(runtime))
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "loop.read_metrics", "arguments": {}},
    }
    good_headers = {
        "Authorization": f"Bearer {issued['access_token']}",
        "X-Loop-Peer-Key": runtime.settings.agent_peer_key,
        "X-Loop-Tunnel-Token": runtime.tunnel_token,
    }
    ok = client.post("/mcp", json=body, headers=good_headers)
    assert ok.json()["result"]["structuredContent"]["service"] == "loop-mcp"
    assert ok.json()["result"]["structuredContent"]["a2uiMessages"]

    bad_peer = client.post(
        "/mcp", json=body, headers={**good_headers, "X-Loop-Peer-Key": "peer-unknown"}
    )
    assert bad_peer.json()["error"]["data"]["reason_code"] == "PEER_NOT_ALLOWED"

    no_token = client.post(
        "/mcp",
        json=body,
        headers={
            "X-Loop-Peer-Key": runtime.settings.agent_peer_key,
            "X-Loop-Tunnel-Token": runtime.tunnel_token,
        },
    )
    assert no_token.json()["error"]["data"]["reason_code"] == "NO_TOKEN"
