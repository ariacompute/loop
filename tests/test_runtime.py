"""Runtime construction (dev + keycloak), tunnel lifecycle and peer maintenance."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from loop.config import load_settings
from loop.errors import TAILCAT_VERSION_MISMATCH, LoopError
from loop.runtime import Runtime, _tailcat_binary


def _keycloak_env() -> dict[str, str]:
    return {
        "LOOP_AUTH_MODE": "keycloak",
        "LOOP_ALLOW_INSECURE_TUNNEL": "1",
        "LOOP_AUDIT_PATH": "/tmp/rt_audit.jsonl",
        "LOOP_ALLOWED_PEERS_FILE": "/tmp/rt_peers.txt",
        "LOOP_TC_PORT": "19200",
        "LOOP_API_PORT": "18000",
        "LOOP_WEB_PORT": "15173",
        "LOOP_MCP_PORT": "19100",
        "LOOP_KC_URL": "http://127.0.0.1:8081",
        "LOOP_KC_REALM": "loop",
        "LOOP_OAUTH_CLIENT_ID": "loop-agent",
        "LOOP_OAUTH_SCOPES": "mcp:read",
        "LOOP_TAILCAT_BIN": "./bin/tailcat",
        "LOOP_TAILCAT_REF": "ref",
        "LOOP_TAILCAT_VERSION_PREFIX": "tailcat",
        "LOOP_PSK_ENV": "LOOP_PSK",
        "LOOP_AGENT_PEER_KEY": "peer-rt",
        "LOOP_WEB_ORIGIN": "http://127.0.0.1:15173",
    }


def test_build_keycloak(monkeypatch) -> None:
    env = _keycloak_env()
    monkeypatch.setattr("loop.config.os.environ", env)
    settings = load_settings(env)
    runtime = Runtime.build(settings)
    assert runtime.dev_provider is None
    assert runtime.verifier is not None
    assert runtime.verifier.jwks_uri.endswith("/certs")


def test_tailcat_binary_gate_and_explicit_degradation(settings, monkeypatch) -> None:
    strict = settings.__class__(**{**settings.__dict__, "allow_insecure_tunnel": False})
    # Explicit insecure mode forces loopback even when a valid binary is present.
    monkeypatch.setattr("loop.runtime.require", lambda s: "/bin/tailcat")
    assert _tailcat_binary(settings) is None
    assert _tailcat_binary(strict) == "/bin/tailcat"

    def mismatch(_settings):
        raise LoopError(TAILCAT_VERSION_MISMATCH, "version mismatch", 503)

    monkeypatch.setattr("loop.runtime.require", mismatch)
    with pytest.raises(LoopError) as cap:
        _tailcat_binary(strict)
    assert cap.value.code == TAILCAT_VERSION_MISMATCH


def test_build_with_peer_already_allowed(settings) -> None:
    Path(settings.allowed_peers_file).write_text(settings.agent_peer_key + "\n", encoding="utf-8")
    runtime = Runtime.build(settings)
    assert runtime.allowed_peers == [settings.agent_peer_key]


def test_real_mode_skips_invalid_default_agent_peer(settings, monkeypatch) -> None:
    nodekey = "nodekey:" + "a" * 64
    Path(settings.allowed_peers_file).write_text(nodekey + "\n", encoding="utf-8")
    strict = settings.__class__(**{**settings.__dict__, "allow_insecure_tunnel": False})
    monkeypatch.setattr("loop.runtime.require", lambda _settings: "/bin/tailcat")
    runtime = Runtime.build(strict)
    # The short demo name must never be injected into a real serve --allow policy.
    assert runtime.allowed_peers == [nodekey]


def test_real_mode_keeps_valid_agent_peer(settings, monkeypatch) -> None:
    nodekey = "nodekey:" + "b" * 64
    Path(settings.allowed_peers_file).write_text(nodekey + "\n", encoding="utf-8")
    strict = settings.__class__(
        **{**settings.__dict__, "allow_insecure_tunnel": False, "agent_peer_key": nodekey}
    )
    monkeypatch.setattr("loop.runtime.require", lambda _settings: "/bin/tailcat")
    runtime = Runtime.build(strict)
    assert runtime.allowed_peers == [nodekey]


def test_start_stop_tunnel(runtime) -> None:
    endpoint = runtime.start_tunnel()
    assert endpoint.startswith("127.0.0.1:")
    assert runtime.tunnel.health() is True
    runtime.stop_tunnel()
    assert runtime.tunnel.mode == "closed"


def test_mcp_url_and_layer_health(runtime) -> None:
    assert runtime.mcp_url == f"http://127.0.0.1:{runtime.settings.tc_port}/mcp"
    layers = runtime.layer_health()
    assert set(layers) == {"auth", "network", "orchestration", "a2ui", "mcp", "contracts", "components", "plugins", "adapters"}
    assert layers["contracts"]["schema_version"] == "1.0"
    assert layers["contracts"]["storage"]["backend"] == "memory"
    assert runtime.storage_backend == "memory"
    assert runtime.adapters is not None
    assert "http://" not in str(layers["adapters"]) and "Bearer" not in str(layers["adapters"])


def test_plugin_pack_opt_in(monkeypatch) -> None:
    env = _keycloak_env()
    monkeypatch.setattr("loop.config.os.environ", env)

    default = Runtime.build(load_settings(env))
    assert default.plugins is not None
    assert default.plugins.all() == ()
    assert default.orchestrator.plugin_dispatch.__module__.endswith("app_platform")

    enabled = Runtime.build(load_settings({**env, "LOOP_PLUGIN_PACK": "integrations"}))
    assert [p.id for p in enabled.plugins.all()] == ["ext-integrations"]
    assert enabled.plugins.get("ext-integrations").lifecycle.state == "loaded"
    assert enabled.orchestrator.plugin_dispatch.__module__.endswith("integrations")


def test_reload_peers(runtime, tmp_path) -> None:
    peer_file = Path(runtime.settings.allowed_peers_file)
    peer_file.parent.mkdir(parents=True, exist_ok=True)
    peer_file.write_text("peerAA\npeerBB\n", encoding="utf-8")
    result = runtime.reload_peers()
    assert set(result) == {"peerAA", "peerBB"}
    assert runtime.allowed_peers == ["peerAA", "peerBB"]


def test_api_app_serves(runtime) -> None:
    from loop.app import create_api_app

    app = create_api_app(runtime)
    client = TestClient(app)
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/catalog").status_code == 401
    client.get("/login", follow_redirects=False)
    assert client.get("/api/catalog").json()["components"]
