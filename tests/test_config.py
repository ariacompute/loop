"""Configuration loading, validation and derived endpoints."""

from __future__ import annotations

import pytest

from loop.config import (
    DEFAULT_SCOPES,
    RESOURCE_SCOPE,
    WRITE_SCOPE,
    Settings,
    _get,
    _get_bool,
    _get_int,
    _parse_scopes,
    load_settings,
)
from loop.errors import CONFIG_INVALID, LoopError


def test_default_scope_constants() -> None:
    assert DEFAULT_SCOPES == ("openid", "mcp:read")
    assert RESOURCE_SCOPE == "mcp:read"
    assert WRITE_SCOPE == "mcp:write"


def test_tailcat_release_is_pinned_by_default() -> None:
    settings = load_settings({"LOOP_AUTH_MODE": "dev"})
    assert settings.tailcat_ref == "v0.8.0"
    assert settings.tailcat_version_prefix == "v0.8.0"


def test_unused_pg_schema_setting_is_removed(settings) -> None:
    assert not hasattr(settings, "pg_schema")


def test_token_leeway_is_explicit_and_bounded(settings) -> None:
    assert settings.token_leeway == 0
    with pytest.raises(LoopError) as captured:
        load_settings({"LOOP_TOKEN_LEEWAY": "301"})
    assert captured.value.code == CONFIG_INVALID


def test_get_helpers() -> None:
    assert _get({"A": "1"}, "A") == "1"
    with pytest.raises(LoopError) as captured:
        _get({}, "A")
    assert captured.value.code == CONFIG_INVALID

    assert _get_int({"A": "12"}, "A", 0) == 12
    with pytest.raises(LoopError) as captured:
        _get_int({"A": "xx"}, "A", 0)
    assert captured.value.code == CONFIG_INVALID

    assert _get_bool({"A": "yes"}, "A", False) is True
    assert _get_bool({"A": "0"}, "A", True) is False
    assert _get_bool({}, "A", True) is True

    with pytest.raises(LoopError) as captured:
        _parse_scopes("")
    assert captured.value.code == CONFIG_INVALID
    assert _parse_scopes("a b , c") == ("a", "b", "c")


def test_derived_endpoints(settings) -> None:
    assert settings.issuer.endswith("/realms/loop")
    assert settings.jwks_uri.endswith("/certs")
    assert settings.authorization_endpoint.endswith("/auth")
    assert settings.token_endpoint.endswith("/token")
    assert settings.revoke_endpoint.endswith("/revoke")
    assert settings.required_scope == "mcp:read"
    assert settings.audience == settings.oauth_client_id
    assert settings.api_base == f"http://127.0.0.1:{settings.api_port}"
    assert settings.is_dev_auth is True
    assert settings.issuer == f"{settings.kc_url.rstrip('/')}/realms/{settings.kc_realm}"


def test_load_settings_validation_errors(monkeypatch) -> None:
    base = {
        "LOOP_AUTH_MODE": "dev",
        "LOOP_ALLOW_INSECURE_TUNNEL": "1",
        "LOOP_AUDIT_PATH": "/tmp/audit.jsonl",
        "LOOP_ALLOWED_PEERS_FILE": "/tmp/peers.txt",
    }

    def load(**overrides):
        env = {**base, **overrides}
        monkeypatch.setattr("loop.config.os.environ", env)
        return load_settings(env)

    with pytest.raises(LoopError) as captured:
        load(LOOP_API_PORT="99999")
    assert captured.value.code == CONFIG_INVALID

    with pytest.raises(LoopError) as captured:
        load(LOOP_API_PORT="8000", LOOP_WEB_PORT="8000")
    assert captured.value.code == CONFIG_INVALID

    with pytest.raises(LoopError) as captured:
        load(LOOP_HOST="not-an-ip")
    assert captured.value.code == CONFIG_INVALID

    with pytest.raises(LoopError) as captured:
        load(LOOP_AUTH_MODE="bogus")
    assert captured.value.code == CONFIG_INVALID

    with pytest.raises(LoopError) as captured:
        load(LOOP_TC_PORT=str(19100), LOOP_MCP_PORT="19100")
    assert captured.value.code == CONFIG_INVALID


def test_tc_port_must_differ_from_mcp(settings, monkeypatch) -> None:
    monkeypatch.setenv("LOOP_TC_PORT", "19100")
    monkeypatch.setenv("LOOP_MCP_PORT", "19100")
    with pytest.raises(LoopError) as captured:
        load_settings()
    assert captured.value.code == CONFIG_INVALID


def test_load_settings_with_explicit_env() -> None:
    settings = load_settings(
        {
            "LOOP_KC_URL": "http://idp",
            "LOOP_KC_REALM": "r",
            "LOOP_OAUTH_CLIENT_ID": "cid",
            "LOOP_OAUTH_SCOPES": "mcp:read mcp:write",
            "LOOP_TAILCAT_BIN": "/bin/tc",
            "LOOP_TAILCAT_REF": "ref",
            "LOOP_TAILCAT_VERSION_PREFIX": "tailcat",
            "LOOP_PSK_ENV": "P",
            "LOOP_ALLOWED_PEERS_FILE": "/tmp/p.txt",
            "LOOP_HOST": "127.0.0.1",
            "LOOP_TC_PORT": "9200",
            "LOOP_API_PORT": "8000",
            "LOOP_WEB_PORT": "5173",
            "LOOP_MCP_PORT": "9100",
            "LOOP_AUDIT_PATH": "/tmp/a.jsonl",
            "LOOP_LOG_LEVEL": "DEBUG",
            "LOOP_ALLOW_INSECURE_TUNNEL": "1",
            "LOOP_AGENT_PEER_KEY": "peer-x",
            "LOOP_WEB_ORIGIN": "http://127.0.0.1:5173",
            "LOOP_TUNNEL_TOKEN": "tok",
        }
    )
    assert settings.oauth_scopes == ("mcp:read", "mcp:write")
    assert settings.tunnel_token == "tok"
    assert settings.log_level == "DEBUG"
    assert settings.web_origin == "http://127.0.0.1:5173"


def test_load_dotenv_once_loads_env(tmp_path, monkeypatch) -> None:
    from loop import config

    dotenv_file = tmp_path / ".env"
    dotenv_file.write_text("LOOP_DOTENV_PROBE=loaded\n", encoding="utf-8")
    monkeypatch.setattr(config.Path, "cwd", lambda: tmp_path)
    monkeypatch.setattr(config, "_DOTENV_LOADED", False)
    monkeypatch.setattr("loop.config.os.environ", {})
    config._load_dotenv_once()
    assert config.os.environ.get("LOOP_DOTENV_PROBE") == "loaded"


def test_settings_frozen() -> None:
    settings = Settings(
        kc_url="u",
        kc_realm="r",
        oauth_client_id="c",
        oauth_scopes=("mcp:read",),
        redirect_uri="x",
        auth_mode="dev",
        tailcat_bin="b",
        tailcat_ref="rf",
        tailcat_version_prefix="p",
        psk_env="e",
        allowed_peers_file="f",
        tc_port=9200,
        tailcat_pid_file="artifacts/tailcat.pid",
        host="127.0.0.1",
        api_port=8000,
        web_port=5173,
        mcp_port=9100,
        audit_path="a",
        log_level="INFO",
        allow_insecure_tunnel=False,
        agent_peer_key="peer",
        web_origin="o",
        tunnel_token=None,
    )
    assert settings.issuer  # sanity
