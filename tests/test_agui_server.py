"""AG-UI HTTP/SSE binding and MCP catalog proxy routes."""

from __future__ import annotations

from ag_ui.core import RunAgentInput
from fastapi.testclient import TestClient

from loop.app import create_api_app


def _run_body() -> dict:
    return RunAgentInput(
        thread_id="thread-1",
        run_id="run-1",
        messages=[],
        forwarded_props={"intent": "Collect one resource metric"},
    ).model_dump(mode="json", by_alias=True)


def test_agui_run_requires_session(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    assert client.post("/api/agui/run", json=_run_body()).status_code == 401


def test_agui_run_streams_official_events(runtime, monkeypatch) -> None:
    async def fake_handle(*, intent, token, peer_key, events, **kwargs):
        await events.step_started("stub")
        await events.a2ui([{"version": "1.0", "deleteSurface": {"surfaceId": "x"}}])
        return {"ok": True}

    monkeypatch.setattr(runtime.orchestrator, "handle", fake_handle)
    client = TestClient(create_api_app(runtime))
    client.get("/login", follow_redirects=False)
    response = client.post("/api/agui/run", json=_run_body())
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert "RUN_STARTED" in response.text
    assert "loop:a2ui" in response.text
    assert "RUN_FINISHED" in response.text


def test_agui_run_rejects_revoked_and_expired_sessions(runtime, monkeypatch) -> None:
    async def fake_handle(*, intent, token, peer_key, events, **kwargs):
        raise AssertionError("revoked/expired sessions must never reach the agent")

    monkeypatch.setattr(runtime.orchestrator, "handle", fake_handle)
    client = TestClient(create_api_app(runtime))
    client.get("/login", follow_redirects=False)
    session = next(iter(runtime.sessions._items.values()))
    session.revoked = True
    assert client.post("/api/agui/run", json=_run_body()).status_code == 401
    session.revoked = False
    session.expires_at = 1.0
    assert client.post("/api/agui/run", json=_run_body()).status_code == 401


def test_agui_run_rejects_invalid_input(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    client.get("/login", follow_redirects=False)
    response = client.post(
        "/api/agui/run",
        content=b"not json",
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "AGUI_INPUT_INVALID"
    assert response.json()["detail"]["message"] == "Invalid AG-UI run input"

    invalid_model = client.post("/api/agui/run", json=["not", "an", "object"])
    assert invalid_model.status_code == 400
    assert invalid_model.json()["detail"]["message"] == "Invalid AG-UI run input"
    assert "ValidationError" not in invalid_model.text


def test_mcp_proxy_lists_tools_and_reads_resource(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    client.get("/login", follow_redirects=False)
    tools = client.post("/api/mcp/call", json={"method": "tools/list"}).json()
    assert [tool["name"] for tool in tools["tools"]] == ["loop.read_metrics", "loop.write_note"]
    resource = client.post(
        "/api/mcp/call",
        json={"method": "resources/read", "params": {"uri": "a2ui://loop/read-metrics"}},
    ).json()
    assert resource["contents"][0]["mimeType"] == "application/a2ui+json"
