"""HTTP layer: auth callbacks, catalog, health, revocation and entrypoint."""

from __future__ import annotations

import asyncio
import time as time_module
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from loop.app import _port_open, _redact_audit_task_id, create_api_app, create_mcp_app, main
from loop.audit import fingerprint, redact
from loop.errors import NONCE_MISMATCH, TAILCAT_MISSING, LoopError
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
    assert client.get("/api/status").json()["network"]["rebuild_error"] is None
    assert client.post("/api/agui/run", json={}).status_code == 401
    screen_origin = f"http://127.0.0.1:{runtime.settings.screen_port}"
    cors = client.get("/healthz", headers={"Origin": screen_origin})
    assert cors.headers["access-control-allow-origin"] == screen_origin


def test_catalog_cards_audit(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    assert client.get("/api/catalog").status_code == 401
    _login(client)
    catalog = client.get("/api/catalog").json()
    assert catalog["a2ui"]["version"] == "1.0"
    assert catalog["agui"]["version"] == "1.0"
    for custom in ("loop:a2ui", "loop:audit", "loop:done", "loop:envelope", "loop:gate"):
        assert custom in catalog["agui"]["customEvents"]
    cards = client.get("/api/cards").json()
    assert "orchestrator" in cards and "specialist" in cards
    merged = client.get("/api/cards.merged").json()
    assert {skill["id"] for skill in merged["card"]["skills"]} >= {"read_metrics", "write_note"}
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
    assert status["auth"]["scopes"] == ["openid", "mcp:read"]
    assert status["auth"]["token"].startswith("token:sha256:")


def test_gate_decision_endpoint(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    decision = {"gate": "before_dispatch", "approved": True}
    assert client.post("/api/gates/run-1/decision", json=decision).status_code == 401
    _login(client)
    session = runtime.sessions.get(client.cookies["loop_session"])
    subject = session.subject
    assert client.get("/api/status").json()["auth"]["subject"] == redact(subject, "subject")
    assert client.post(
        "/api/gates/run-1/decision",
        content="not json",
        headers={"content-type": "application/json"},
    ).status_code == 400
    assert client.post("/api/gates/run-1/decision", json={"gate": 1, "approved": True}).status_code == 400
    assert client.post("/api/gates/run-1/decision", json={"gate": "before_dispatch", "approved": "yes"}).status_code == 400
    assert client.post("/api/gates/run-1/decision", json=decision).status_code == 409
    runtime.gates.request("run-1", "before_dispatch", subject)
    assert client.post("/api/gates/run-1/decision", json=decision).json() == {"ok": True}
    assert client.post("/api/gates/run-1/decision", json=decision).status_code == 409
    audits = [
        event
        for event in runtime.audit.recent()
        if event.layer == "gate" and event.action.endswith("before_dispatch")
    ]
    assert any(event.action == "decision:before_dispatch" and event.decision == "allow" for event in audits)
    assert any(event.action == "decision-rejected:before_dispatch" and event.decision == "deny" for event in audits)
    assert all(event.subject.startswith("subject:sha256:") for event in audits)


def test_dev_sessions_cannot_approve_each_others_gates(runtime) -> None:
    client_a = TestClient(create_api_app(runtime))
    client_b = TestClient(create_api_app(runtime))
    _login(client_a)
    _login(client_b)
    subject_a = client_a.get("/api/status").json()["auth"]["subject"]
    subject_b = client_b.get("/api/status").json()["auth"]["subject"]
    assert subject_a.startswith("subject:sha256:")
    assert subject_b.startswith("subject:sha256:")
    assert subject_a != subject_b
    raw_a = runtime.sessions.get(client_a.cookies["loop_session"]).subject
    raw_b = runtime.sessions.get(client_b.cookies["loop_session"]).subject
    assert subject_a == redact(raw_a, "subject")
    assert subject_b == redact(raw_b, "subject")

    runtime.gates.request("cross-session", "before_dispatch", raw_a)
    decision = {"gate": "before_dispatch", "approved": True}
    assert client_b.post("/api/gates/cross-session/decision", json=decision).status_code == 409
    assert client_a.post("/api/gates/cross-session/decision", json=decision).json() == {"ok": True}


def test_audit_endpoint_never_exposes_raw_task_id(runtime) -> None:
    # The read-path helper also fingerprints values inserted without going
    # through AuditLog.record (e.g. legacy events loaded from another backend).
    assert _redact_audit_task_id("raw-task") == fingerprint("raw-task")
    client = TestClient(create_api_app(runtime))
    _login(client)
    raw = "raw-gate-task-id"
    runtime.audit.record(
        layer="workflow",
        action="gate:before_dispatch",
        decision="allow",
        subject="subject:sha256:abcdef12",
        reason_code="OK",
        detail={"task_id": raw, "gate": "before_dispatch"},
    )
    events = client.get("/api/audit").json()["events"]
    visible = [event for event in events if event["action"] == "gate:before_dispatch"]
    assert visible
    assert all(event["detail"]["task_id"] == fingerprint(raw) for event in visible)
    assert _redact_audit_task_id(fingerprint(raw)) == fingerprint(raw)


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
    runtime.pending.add(PendingAuth(state="s1", verifier="v", scopes=("openid", "mcp:read"), nonce="n1"))
    monkeypatch.setattr(
        "loop.app.OAuthClient.exchange_code",
        AsyncMock(
            return_value=TokenSet(
                access_token="at", expires_in=300, scope="openid mcp:read", id_token="idt"
            )
        ),
    )
    monkeypatch.setattr(
        runtime.verifier,
        "verify",
        AsyncMock(return_value=TokenClaims(subject="alice", scopes=("mcp:read",), raw={"jti": "j1"})),
    )
    monkeypatch.setattr(
        runtime.verifier,
        "verify_id_token",
        AsyncMock(return_value={"sub": "alice", "nonce": "n1"}),
    )
    client = TestClient(create_api_app(runtime))
    resp = client.get("/callback?code=x&state=s1", follow_redirects=False)
    assert resp.status_code == 303
    assert runtime.sessions.get(client.cookies["loop_session"]) is not None
    verified = [event for event in runtime.audit.recent() if event.action == "token_verify"]
    assert verified
    assert verified[-1].to_dict()["detail"]["subject"] == redact("alice", "subject")


def test_callback_rejects_nonce_mismatch(runtime, monkeypatch) -> None:
    runtime.dev_provider = None
    runtime.pending.add(PendingAuth(state="s2", verifier="v", scopes=("openid", "mcp:read"), nonce="n1"))
    monkeypatch.setattr(
        "loop.app.OAuthClient.exchange_code",
        AsyncMock(return_value=TokenSet(access_token="at", id_token="idt")),
    )
    monkeypatch.setattr(
        runtime.verifier,
        "verify",
        AsyncMock(return_value=TokenClaims(subject="alice", scopes=("mcp:read",), raw={})),
    )
    monkeypatch.setattr(
        runtime.verifier,
        "verify_id_token",
        AsyncMock(side_effect=LoopError(NONCE_MISMATCH, "nonce mismatch", 401)),
    )
    client = TestClient(create_api_app(runtime))
    resp = client.get("/callback?code=x&state=s2", follow_redirects=False)
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == NONCE_MISMATCH
    assert client.cookies.get("loop_session") is None


def test_callback_rejects_id_token_subject_mismatch(runtime, monkeypatch) -> None:
    runtime.dev_provider = None
    runtime.pending.add(PendingAuth(state="s3", verifier="v", scopes=("openid", "mcp:read"), nonce="n1"))
    monkeypatch.setattr(
        "loop.app.OAuthClient.exchange_code",
        AsyncMock(return_value=TokenSet(access_token="at", id_token="idt")),
    )
    monkeypatch.setattr(
        runtime.verifier,
        "verify",
        AsyncMock(return_value=TokenClaims(subject="alice", scopes=("mcp:read",), raw={})),
    )
    monkeypatch.setattr(
        runtime.verifier,
        "verify_id_token",
        AsyncMock(return_value={"sub": "bob", "nonce": "n1"}),
    )
    client = TestClient(create_api_app(runtime))
    resp = client.get("/callback?code=x&state=s3", follow_redirects=False)
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == NONCE_MISMATCH


def test_revoke_and_logout(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    _login(client)
    raw_jti = runtime.sessions.get(client.cookies["loop_session"]).jti
    assert client.post("/api/revoke").json() == {
        "revoked": True, "jti": redact(raw_jti, "jti")
    }
    revocations = [event for event in runtime.audit.recent() if event.action == "token_revoke"]
    assert revocations
    assert revocations[-1].to_dict()["detail"]["jti"] == redact(raw_jti, "jti")
    assert client.post("/api/logout").json()["ok"] is True
    assert client.post("/api/logout").json()["ok"] is True


def test_revoked_session_cannot_read_platform_routes(runtime) -> None:
    client = TestClient(create_api_app(runtime))
    _login(client)
    assert client.get("/api/cards").status_code == 200
    assert client.post("/api/revoke").status_code == 200
    assert client.get("/api/cards").status_code == 401
    status = client.get("/api/status")
    assert status.status_code == 200
    assert status.json()["auth"]["revoked"] is True
    assert status.json()["auth"]["authenticated"] is False
    assert "mcp:read" in status.json()["auth"]["scopes"]
    assert status.json()["auth"]["token"] is None
    assert client.post("/api/mcp/call", json={"method": "tools/list"}).status_code == 401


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


def test_peers_remove(runtime, monkeypatch) -> None:
    client = TestClient(create_api_app(runtime))
    _login(client)
    to_thread_calls = []
    real_to_thread = asyncio.to_thread

    async def tracked_to_thread(func, *args):
        to_thread_calls.append(func)
        return await real_to_thread(func, *args)

    monkeypatch.setattr("loop.app.asyncio.to_thread", tracked_to_thread)
    rem = client.post("/api/peers/remove").json()
    assert rem["removed"].startswith("peer:sha256:")
    # The TestClient app never starts a tunnel, so the network layer is not ready.
    assert rem["rebuilt"] is False
    # The blocking rebuild runs off the request's event-loop thread.
    assert to_thread_calls == [runtime.remove_peer]
    runtime.set_peers([runtime.settings.agent_peer_key])

    def fail_rebuild(peer):
        raise LoopError(TAILCAT_MISSING, "tunnel rebuild failed", 503)

    monkeypatch.setattr(runtime, "remove_peer", fail_rebuild)
    seq = runtime.audit.last_seq
    failed = client.post("/api/peers/remove")
    assert failed.status_code == 503
    assert failed.json()["detail"]["code"] == TAILCAT_MISSING
    assert failed.json()["detail"]["message"] == "tunnel rebuild failed"
    events = runtime.audit.recent(1)
    assert events[-1].seq > seq
    assert events[-1].action == "allowlist_update"
    assert events[-1].decision == "deny"
    assert events[-1].reason_code == TAILCAT_MISSING

    # The real failure mode is an OS error from Popen, not a LoopError. It must
    # use the same structured contract and leave the same deny audit trail.
    def fail_os_rebuild(peer):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(runtime, "remove_peer", fail_os_rebuild)
    seq = runtime.audit.last_seq
    failed_os = client.post("/api/peers/remove")
    assert failed_os.status_code == 503
    assert failed_os.json()["detail"]["code"] == TAILCAT_MISSING
    assert "OS error" in failed_os.json()["detail"]["message"]
    events = runtime.audit.recent(1)
    assert events[-1].seq > seq
    assert events[-1].action == "allowlist_update"
    assert events[-1].decision == "deny"
    assert events[-1].reason_code == TAILCAT_MISSING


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
    bad_json = client.post(
        "/api/mcp/call", content="not json", headers={"content-type": "application/json"}
    )
    assert bad_json.status_code == 400
    bad_params = client.post(
        "/api/mcp/call", json={"method": "tools/call", "params": ["bad"]}
    )
    assert bad_params.status_code == 400

    listed = client.post("/api/mcp/call", json={"method": "tools/list"}).json()
    assert [tool["name"] for tool in listed["tools"]] == ["loop.read_metrics", "loop.write_note"]
    assert all("scope" not in tool for tool in listed["tools"])
    resource = client.post("/api/mcp/call", json={"method": "resources/read"}).json()
    assert resource["contents"][0]["mimeType"] == "application/a2ui+json"

    body = {
        "method": "tools/call",
        "params": {"name": "loop.read_metrics", "arguments": {}},
    }
    allowed = client.post("/api/mcp/call", json=body).json()
    assert allowed["structuredContent"]

    client.post("/api/peers/remove")
    for payload in ({"method": "tools/list"}, {"method": "resources/read"}, body):
        denied = client.post("/api/mcp/call", json=payload).json()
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
