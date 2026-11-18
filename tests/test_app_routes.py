"""HTTP layer: auth callbacks, catalog, health, revocation and entrypoint."""

from __future__ import annotations

import time as time_module
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from loop.app import _port_open, create_api_app, create_mcp_app, main
from loop.oauth.client import TokenSet
from loop.oauth.verifier import TokenClaims
from loop.session import PendingAuth


def test_port_open_unit() -> None:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        port = int(s.getsockname()[1])
        assert _port_open(port) is True
    assert _port_open(1) is False


def test_health_and_status(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    health = client.get("/healthz").json()
    assert isinstance(health["ok"], bool)
    assert health["layers"]["a2ui"]["ok"] is True
    assert client.get("/api/status").json()["auth"]["authenticated"] is False
    assert client.post("/api/agui/run", json={}).status_code == 401
    screen_origin = f"http://127.0.0.1:{runtime.settings.screen_port}"
    cors = client.get("/healthz", headers={"Origin": screen_origin})
    assert cors.headers["access-control-allow-origin"] == screen_origin


def test_catalog_cards_audit(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    catalog = client.get("/api/catalog").json()
    assert catalog["a2ui"]["version"] == "1.0"
    assert catalog["agui"]["version"] == "1.0"
    for custom in ("loop:a2ui", "loop:audit", "loop:done", "loop:envelope", "loop:gate"):
        assert custom in catalog["agui"]["customEvents"]
    cards = client.get("/api/cards").json()
    assert "orchestrator" in cards and "specialist" in cards
    assert "events" in client.get("/api/audit").json()


def _login(client: TestClient) -> None:
    resp = client.get("/login", follow_redirects=False)
    assert resp.status_code in (302, 303)
    assert "loop_session" in client.cookies


def test_login_dev_and_status(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    _login(client)
    status = client.get("/api/status").json()
    assert status["auth"]["authenticated"] is True
    assert status["auth"]["scopes"] == ["mcp:read"]
    assert status["auth"]["token"].startswith("token:sha256:")


def test_login_keycloak_redirect(runtime) -> None:
    runtime.dev_provider = None
    client = TestClient(create_api_app(runtime))
    resp = client.get("/login", follow_redirects=False)
    assert resp.status_code == 302
    assert runtime.settings.authorization_endpoint in resp.headers["location"]


def test_callback_error_and_validation(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    assert client.get("/callback?error=access_denied", follow_redirects=False).status_code == 400
    runtime.pending.add(PendingAuth(state="s1", verifier="v", scopes=("mcp:read",)))
    assert client.get("/callback?code=x&state=wrong", follow_redirects=False).status_code == 400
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
    client = TestClient(create_api_app(runtime))
    resp = client.get("/callback?code=x&state=s1", follow_redirects=False)
    assert resp.status_code == 303
    assert runtime.sessions.get(client.cookies["loop_session"]) is not None


def test_revoke_and_logout(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    _login(client)
    assert client.post("/api/revoke").json()["revoked"] is True
    assert client.post("/api/logout").json()["ok"] is True
    assert client.post("/api/logout").json()["ok"] is True


def test_revoke_keycloak_branch(runtime, monkeypatch) -> None:
    runtime.dev_provider = None
    session = runtime.sessions.create(
        access_token="tok", scopes=("mcp:read",), subject="alice",
        expires_at=time_module.time() + 300, jti="j9",
    )
    runtime.verifier.revoke("j9")

    async def boom(*a, **k):
        from loop.errors import LoopError

        raise LoopError("AUTH_REJECTED", "revoke failed", 400)

    monkeypatch.setattr("loop.app.OAuthClient.revoke", boom)
    client = TestClient(create_api_app(runtime))
    client.cookies.set("loop_session", session.session_id)
    assert client.post("/api/revoke").json()["revoked"] is True


def test_peers_remove(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    _login(client)
    rem = client.post("/api/peers/remove").json()
    assert rem["removed"].startswith("peer:sha256:")
    runtime.set_peers([runtime.settings.agent_peer_key])


def test_static_frontend_branches(runtime, monkeypatch, tmp_path) -> None:
    class _MissingPath(Path):
        def resolve(self, *a, **k):  # type: ignore[override]
            return Path("/tmp/a/b/c/d/loop-no-such-dist-root")

    monkeypatch.setattr("loop.app.Path", _MissingPath)
    client = TestClient(create_api_app(runtime))
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Front-end assets are not built" in resp.text

    # The built-assets branch must not depend on whether the developer ran `make build`
    # locally: create a throwaway dist tree and point the app at it explicitly.
    root = tmp_path / "loop"
    dist = root / "web" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<h1>built console</h1>", encoding="utf-8")

    class _BuiltPath(Path):
        def resolve(self, *a, **k):  # type: ignore[override]
            return root / "src" / "loop" / "app.py"

    monkeypatch.setattr("loop.app.Path", _BuiltPath)
    built = TestClient(create_api_app(runtime))
    resp = built.get("/")
    assert resp.status_code == 200
    assert "built console" in resp.text


def test_mcp_proxy_requires_session(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    resp = client.post("/api/mcp/call", json={"method": "tools/list"})
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == "SESSION_MISSING"


def test_mcp_proxy_tools_call_allow_and_deny(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    client.get("/login", follow_redirects=False)

    invalid = client.post("/api/mcp/call", json={"method": "bogus"})
    assert invalid.status_code == 400
    assert invalid.json()["detail"]["code"] == "MCP_METHOD_INVALID"

    body = {
        "method": "tools/call",
        "params": {"name": "loop.read_metrics", "arguments": {}},
    }
    allowed = client.post("/api/mcp/call", json=body).json()
    assert allowed["structuredContent"]

    client.post("/api/peers/remove")
    denied = client.post("/api/mcp/call", json=body).json()
    assert denied["isError"] is True
    assert "PEER_NOT_ALLOWED" in denied["content"][0]["text"]


def test_mcp_app_healthz(runtime) -> None:
    client = TestClient(create_mcp_app(runtime))
    assert client.get("/healthz").json()["ok"] is True


@pytest.mark.parametrize("port_ready_after", [2, None])
def test_main_entrypoint(monkeypatch, port_ready_after) -> None:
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
    port_probe = {"n": 0}

    def fake_port_open(port):  # type: ignore[no-untyped-def]
        port_probe["n"] += 1
        return port_ready_after is not None and port_probe["n"] >= port_ready_after

    if port_ready_after is None:
        monkeypatch.setattr("loop.app.time.sleep", lambda _: None)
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
    assert port_probe["n"] == (100 if port_ready_after is None else port_ready_after)
