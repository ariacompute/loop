"""End-to-end chain (in-process): auth -> orchestration -> two gates -> UI message -> revocation."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from loop.a2a import AgentCard, Orchestrator, SpecialistAgent
from loop.a2ui import A2UIStreamState, parse_message
from loop.app import create_api_app, create_mcp_app


async def _run(runtime, intent: str, token: str, peer: str):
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
        runtime.orchestrator_card, specialist, runtime.specialist_card, runtime.audit
    )
    events: list[tuple[str, dict]] = []

    async def emit(event: str, data: dict) -> None:
        events.append((event, data))

    try:
        result = await orchestrator.handle(
            intent=intent, token=token, peer_key=peer, emit=emit
        )
    finally:
        await client.aclose()
    return result, events


def _a2ui_events(events):
    return [(name, data) for name, data in events if name.startswith("a2ui.")]


async def test_full_flow_success(runtime, issued) -> None:
    peer = runtime.settings.agent_peer_key
    result, events = await _run(runtime, "Collect one resource metric", issued["access_token"], peer)
    assert result["ok"] is True

    names = [name for name, _ in events]
    assert "a2ui.createSurface" in names
    assert "a2ui.updateComponents" in names
    assert "a2ui.updateDataModel" in names
    assert names[-1] == "done"

    state = A2UIStreamState()
    for name, data in _a2ui_events(events):
        state.apply(parse_message(data))
    assert "main" in state.surfaces
    assert "root" in state.components
    assert "metrics-card" in state.components


async def test_write_requires_scope(runtime, issued) -> None:
    peer = runtime.settings.agent_peer_key
    result, events = await _run(runtime, "Write an ops note", issued["access_token"], peer)
    assert result["ok"] is False
    assert result["reason_code"] == "SCOPE_DENIED"
    ui = _a2ui_events(events)
    last = ui[-1][1]["updateComponents"]["components"][0]
    assert last["tone"] == "danger"
    assert "SCOPE_DENIED" in last["text"]


async def test_revoked_token_blocks_resources(runtime, issued) -> None:
    peer = runtime.settings.agent_peer_key
    runtime.verifier.revoke(issued["jti"])
    result, _ = await _run(runtime, "Collect one resource metric", issued["access_token"], peer)
    assert result["ok"] is False
    assert result["reason_code"] == "TOKEN_REVOKED"


async def test_peer_removed_blocks_resources(runtime, issued) -> None:
    peer = runtime.settings.agent_peer_key
    runtime.remove_peer(peer)
    result, _ = await _run(runtime, "Collect one resource metric", issued["access_token"], peer)
    assert result["ok"] is False
    assert result["reason_code"] == "PEER_NOT_ALLOWED"


async def test_write_note_succeeds_with_scope(runtime) -> None:
    import json as _json

    runtime.remove_peer(runtime.settings.agent_peer_key)
    runtime.set_peers([runtime.settings.agent_peer_key])
    issued = runtime.dev_provider.issue(scopes=("mcp:read", "mcp:write"))
    peer = runtime.settings.agent_peer_key
    result, events = await _run(runtime, "Write an ops note", issued["access_token"], peer)
    assert result["ok"] is True
    blob = _json.dumps(_a2ui_events(events))
    assert "Note written" in blob


async def test_capability_must_be_declared(runtime, issued) -> None:
    peer = runtime.settings.agent_peer_key
    empty_card = AgentCard(name="empty", description="no skills", endpoint="loop://empty")
    orchestrator = Orchestrator(
        runtime.orchestrator_card, runtime.specialist, empty_card, runtime.audit
    )
    events: list[tuple[str, dict]] = []

    async def emit(event: str, data: dict) -> None:
        events.append((event, data))

    result = await orchestrator.handle(
        intent="Collect one resource metric", token=issued["access_token"], peer_key=peer, emit=emit
    )
    assert result["ok"] is False
    assert result["reason_code"] == "CAPABILITY_DENIED"
    assert events[-1][0] == "done"


def test_api_health_and_dev_login(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)

    health = client.get("/healthz").json()
    assert health["layers"]["a2ui"]["ok"] is True
    assert health["layers"]["mcp"]["ok"] is True

    login = client.get("/login", follow_redirects=False)
    assert login.status_code == 303
    assert "loop_session" in login.cookies

    status = client.get("/api/status").json()
    assert status["auth"]["authenticated"] is True
    assert status["auth"]["scopes"] == ["mcp:read"]
    assert status["network"]["allowed_peers"] >= 1


def test_mcp_endpoint_enforces_dual_gate(runtime, issued) -> None:
    app = create_mcp_app(runtime)
    client = TestClient(app)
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
    assert ok.status_code == 200
    assert ok.json()["result"]["structuredContent"]["service"] == "loop-mcp"

    bad_peer = client.post(
        "/mcp", json=body, headers={**good_headers, "X-Loop-Peer-Key": "peer-unknown"}
    )
    assert bad_peer.json()["error"]["data"]["reason_code"] == "PEER_NOT_ALLOWED"

    no_tunnel = client.post(
        "/mcp",
        json=body,
        headers={
            "Authorization": f"Bearer {issued['access_token']}",
            "X-Loop-Peer-Key": runtime.settings.agent_peer_key,
        },
    )
    assert no_tunnel.json()["error"]["data"]["reason_code"] == "PEER_NOT_ALLOWED"

    no_token = client.post(
        "/mcp",
        json=body,
        headers={
            "X-Loop-Peer-Key": runtime.settings.agent_peer_key,
            "X-Loop-Tunnel-Token": runtime.tunnel_token,
        },
    )
    assert no_token.json()["error"]["data"]["reason_code"] == "NO_TOKEN"
