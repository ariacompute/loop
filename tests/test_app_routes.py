"""HTTP layer: every route, auth callbacks, SSE streaming, and the entrypoint."""

from __future__ import annotations

import time as time_module
from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from loop.app import (
    StreamChannel,
    _port_open,
    _run_round,
    create_api_app,
    create_mcp_app,
    main,
)
from loop.oauth.client import TokenSet
from loop.oauth.verifier import TokenClaims
from loop.session import PendingAuth, SessionState


def test_port_open_unit() -> None:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        port = int(s.getsockname()[1])
        assert _port_open(port) is True
    assert _port_open(1) is False


def test_health_and_status(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)
    health = client.get("/healthz").json()
    assert isinstance(health["ok"], bool)
    assert health["layers"]["a2ui"]["ok"] is True

    # no session -> _session_of returns None, status reports unauthenticated
    status = client.get("/api/status").json()
    assert status["auth"]["authenticated"] is False

    # a protected route without session -> 401 exercises _require_session
    assert client.post("/api/intent", json={"intent": "x"}).status_code == 401


def test_catalog_cards_audit(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)
    catalog = client.get("/api/catalog").json()
    assert catalog["version"] == "v0.9"
    assert "createSurface" in catalog["operations"]
    assert catalog["components"]
    cards = client.get("/api/cards").json()
    assert "orchestrator" in cards and "specialist" in cards and "peer_orchestrator" in cards
    audit = client.get("/api/audit").json()
    assert "events" in audit


def _login(client: TestClient, runtime) -> None:
    resp = client.get("/login", follow_redirects=False)
    assert resp.status_code in (302, 303)
    assert "loop_session" in client.cookies


def test_login_dev_and_status(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)
    _login(client, runtime)
    status = client.get("/api/status").json()
    assert status["auth"]["authenticated"] is True
    assert status["auth"]["scopes"] == ["mcp:read"]
    assert status["auth"]["token"].startswith("token:sha256:")


def test_login_keycloak_redirect(runtime) -> None:
    runtime.dev_provider = None
    app = create_api_app(runtime)
    client = TestClient(app)
    resp = client.get("/login", follow_redirects=False)
    assert resp.status_code == 302
    assert runtime.settings.authorization_endpoint in resp.headers["location"]


def test_callback_error_and_validation(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)

    assert client.get("/callback?error=access_denied", follow_redirects=False).status_code == 400

    runtime.pending.add(PendingAuth(state="s1", verifier="v", scopes=("mcp:read",)))
    # state mismatch
    assert client.get("/callback?code=x&state=wrong", follow_redirects=False).status_code == 400
    # valid state but missing code
    assert client.get("/callback?state=s1", follow_redirects=False).status_code == 400


def test_callback_success(runtime, monkeypatch) -> None:
    runtime.dev_provider = None
    runtime.pending.add(PendingAuth(state="s1", verifier="v", scopes=("mcp:read",)))
    monkeypatch.setattr(
        "loop.app.OAuthClient.exchange_code",
        AsyncMock(return_value=TokenSet(access_token="at", expires_in=300, scope="mcp:read")),
    )
    monkeypatch.setattr(
        runtime.verifier,
        "verify",
        AsyncMock(return_value=TokenClaims(subject="alice", scopes=("mcp:read",), raw={"jti": "j1"})),
    )
    app = create_api_app(runtime)
    client = TestClient(app)
    resp = client.get("/callback?code=x&state=s1", follow_redirects=False)
    assert resp.status_code == 303
    assert "loop_session" in client.cookies
    assert runtime.sessions.get(client.cookies["loop_session"]) is not None


def test_revoke_and_logout(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)
    _login(client, runtime)
    assert client.post("/api/revoke").json()["revoked"] is True
    assert client.post("/api/logout").json()["ok"] is True

    # logout is idempotent without an active session
    assert client.post("/api/logout").json()["ok"] is True


def test_revoke_keycloak_branch(runtime, monkeypatch) -> None:
    runtime.dev_provider = None
    session = runtime.sessions.create(
        access_token="tok", scopes=("mcp:read",), subject="alice",
        expires_at=time_module.time() + 300, jti="j9",
    )
    runtime.verifier.revoke("j9")  # ensure no-op safe
    app = create_api_app(runtime)
    client = TestClient(app)
    client.cookies.set("loop_session", session.session_id)

    from loop.errors import LoopError

    async def boom(*a, **k):
        raise LoopError("AUTH_REJECTED", "revoke failed", 400)

    monkeypatch.setattr("loop.app.OAuthClient.revoke", boom)
    resp = client.post("/api/revoke")
    assert resp.json()["revoked"] is True


def test_peers_remove_and_events(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)
    _login(client, runtime)
    rem = client.post("/api/peers/remove").json()
    assert rem["removed"].startswith("peer:sha256:")
    # re-add so subsequent tests are unaffected
    runtime.set_peers([runtime.settings.agent_peer_key])

    # Official A2UI action envelope with resolved context.
    events = client.post(
        "/api/events",
        json={
            "action": {
                "name": "loop:refresh",
                "surfaceId": "main",
                "sourceComponentId": "refresh-btn",
                "context": {"value": "collect metrics"},
            },
            "surfaceId": "main",
        },
    ).json()
    assert "stream_id" in events
    # Legacy form still supported.
    assert "stream_id" in client.post("/api/events", json={"action": "loop:refresh"}).json()


def test_intent_requires_session(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)
    assert client.post("/api/intent", json={"intent": "x"}).status_code == 401


def test_intent_and_stream(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)
    _login(client, runtime)
    resp = client.post("/api/intent", json={"intent": "Collect one resource metric"})
    stream_id = resp.json()["stream_id"]

    lines: list[str] = []
    with client.stream("GET", f"/api/stream/{stream_id}") as r:
        for line in r.iter_lines():
            lines.append(line)
    blob = "\n".join(lines)
    assert "a2ui.createSurface" in blob
    assert "a2ui.updateDataModel" in blob
    assert "a2ui.updateComponents" in blob
    assert '"version":"v0.9"' in blob
    assert "done" in blob


def test_stream_unknown_id(runtime) -> None:
    app = create_api_app(runtime)
    client = TestClient(app)
    assert client.get("/api/stream/nope").status_code == 404


def test_stream_empty_done_channel(runtime) -> None:
    app = create_api_app(runtime)
    channel = StreamChannel(stream_id="empty")
    channel.done = True
    app.state.streams["empty"] = channel
    client = TestClient(app)
    with client.stream("GET", "/api/stream/empty") as r:
        blob = "\n".join(r.iter_lines())
    assert r.status_code == 200
    # idle timeout branch and done/empty break are exercised without emitting events
    assert isinstance(blob, str)


def test_stream_tick_and_audit_flushing(runtime, monkeypatch) -> None:
    state = {"t": 0}

    def fake_time() -> float:
        state["t"] += 1000
        return state["t"]

    monkeypatch.setattr("loop.app.time.time", fake_time)
    app = create_api_app(runtime)
    client = TestClient(app)
    _login(client, runtime)
    resp = client.post("/api/intent", json={"intent": "Collect metrics"})
    stream_id = resp.json()["stream_id"]
    with client.stream("GET", f"/api/stream/{stream_id}") as r:
        blob = "\n".join(r.iter_lines())
    assert "tick" in blob
    assert "audit" in blob


def test_placeholder_when_no_dist(runtime, monkeypatch) -> None:
    class _FakePath(Path):
        def resolve(self, *a, **k):  # type: ignore[override]
            return Path("/tmp/a/b/c/d/loop-no-such-dist-root")

    monkeypatch.setattr("loop.app.Path", _FakePath)
    app = create_api_app(runtime)
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Front-end assets are not built" in resp.text


def test_mcp_app_healthz(runtime) -> None:
    app = create_mcp_app(runtime)
    client = TestClient(app)
    health = client.get("/healthz").json()
    assert health["ok"] is True


async def test_run_round_loop_error(runtime, monkeypatch) -> None:
    from loop.errors import LoopError

    async def boom(*a, **k):
        raise LoopError("BAD", "boom", 400)

    monkeypatch.setattr(runtime.orchestrator, "handle", boom)
    channel = StreamChannel(stream_id="x")
    session = SessionState(session_id="s", access_token="t")
    await _run_round(runtime, channel, session, "intent")
    events = []
    while not channel.queue.empty():
        events.append(channel.queue.get_nowait())
    assert any(ev[0] == "error" for ev in events)
    assert channel.done is True


async def test_run_round_generic_exception(runtime, monkeypatch) -> None:
    async def boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(runtime.orchestrator, "handle", boom)
    channel = StreamChannel(stream_id="x")
    session = SessionState(session_id="s", access_token="t")
    await _run_round(runtime, channel, session, "intent")
    assert channel.done is True


def test_main_entrypoint(monkeypatch) -> None:
    calls: dict[str, int] = {"run": 0}

    def fake_run(*a, **k):
        calls["run"] += 1

    monkeypatch.setattr("loop.app.uvicorn.run", fake_run)
    monkeypatch.setattr("loop.runtime.Runtime.start_tunnel", lambda self: "ok")

    class _NoThread:
        def __init__(self, *a, **k) -> None:
            pass

        def start(self) -> None:
            pass

    monkeypatch.setattr("loop.app.threading.Thread", _NoThread)
    # First probe fails (so the for-loop body + time.sleep runs once), then succeeds.
    port_probe = {"n": 0}

    def fake_port_open(port):  # type: ignore[no-untyped-def]
        port_probe["n"] += 1
        return port_probe["n"] > 1

    monkeypatch.setattr("loop.app._port_open", fake_port_open)

    monkeypatch.setenv("LOOP_AUTH_MODE", "dev")
    monkeypatch.setenv("LOOP_ALLOW_INSECURE_TUNNEL", "1")
    monkeypatch.setenv("LOOP_AUDIT_PATH", "/tmp/loop_main_audit.jsonl")
    monkeypatch.setenv("LOOP_ALLOWED_PEERS_FILE", "/tmp/loop_main_peers.txt")
    monkeypatch.setenv("LOOP_API_PORT", "18099")
    monkeypatch.setenv("LOOP_WEB_PORT", "15199")
    monkeypatch.setenv("LOOP_MCP_PORT", "19199")
    monkeypatch.setenv("LOOP_TC_PORT", "19299")
    monkeypatch.setenv("LOOP_AGENT_PEER_KEY", "peer-main")
    monkeypatch.setenv("LOOP_WEB_ORIGIN", "http://127.0.0.1:15199")

    main()
    assert calls["run"] == 1
