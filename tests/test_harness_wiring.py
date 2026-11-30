"""Configuration, runtime and backwards-compatibility wiring for harness."""

from __future__ import annotations

import pytest

from loop.config import Settings, load_settings
from loop.errors import CONFIG_INVALID, LoopError
from loop.harness.llm import OpenAICompatibleProvider


def test_defaults_do_not_open_sockets() -> None:
    settings = load_settings({})
    assert settings.harness_enabled is True
    assert settings.harness_llm_provider == "mock"
    assert settings.harness_llm_allowed_hosts == ()
    assert settings.harness_dir == "./harness"


@pytest.mark.parametrize(
    "env",
    [
        {"LOOP_HARNESS_K": "0"},
        {"LOOP_HARNESS_K": "6"},
        {"LOOP_HARNESS_MODE": "bogus"},
        {"LOOP_HARNESS_ROUNDS": "0"},
        {"LOOP_HARNESS_THRESHOLD": "-0.1"},
        {"LOOP_HARNESS_MIN_VALID_RATIO": "-0.1"},
        {"LOOP_HARNESS_MIN_VALID_RATIO": "1.1"},
        {"LOOP_HARNESS_MAX_METRIC_DROP": "-0.1"},
        {"LOOP_HARNESS_MAX_CHARS": "0"},
        {"LOOP_HARNESS_MAX_CONCURRENCY": "0"},
        {"LOOP_HARNESS_LLM_TIMEOUT": "0"},
        {"LOOP_HARNESS_LLM_PROVIDER": "bogus"},
        {"LOOP_HARNESS_LLM_PROVIDER": "openai"},
        {"LOOP_HARNESS_LLM_PROVIDER": "openai", "LOOP_HARNESS_LLM_BASE_URL": "https://api.ok"},
        {
            "LOOP_HARNESS_LLM_PROVIDER": "openai",
            "LOOP_HARNESS_LLM_BASE_URL": "https://api.ok",
            "LOOP_HARNESS_LLM_MODEL": "m",
        },
        {
            "LOOP_HARNESS_LLM_PROVIDER": "openai",
            "LOOP_HARNESS_LLM_BASE_URL": "https://api.ok",
            "LOOP_HARNESS_LLM_MODEL": "m",
            "LOOP_HARNESS_LLM_KEY_ENV": "",
            "LOOP_HARNESS_LLM_ALLOWED_HOSTS": "api.ok",
        },
    ],
)
def test_config_validation(env: dict[str, str]) -> None:
    with pytest.raises(LoopError) as exc:
        load_settings(env)
    assert exc.value.code == CONFIG_INVALID


def test_openai_config_success() -> None:
    settings = load_settings(
        {
            "LOOP_HARNESS_LLM_PROVIDER": "openai",
            "LOOP_HARNESS_LLM_BASE_URL": "https://api.ok",
            "LOOP_HARNESS_LLM_MODEL": "m",
            "LOOP_HARNESS_LLM_ALLOWED_HOSTS": "api.ok",
        }
    )
    assert settings.harness_llm_allowed_hosts == ("api.ok",)


def test_settings_frozen_with_defaults() -> None:
    settings = Settings(
        kc_url="http://k",
        kc_realm="r",
        oauth_client_id="c",
        oauth_scopes=("mcp:read",),
        redirect_uri="http://x/cb",
        auth_mode="dev",
        tailcat_bin="./bin/tailcat",
        tailcat_ref="ref",
        tailcat_version_prefix="tailcat",
        psk_env="LOOP_PSK",
        allowed_peers_file="./keys/peers.txt",
        host="127.0.0.1",
        tc_port=9200,
        tailcat_pid_file="./artifacts/tailcat.pid",
        api_port=8000,
        web_port=5173,
        mcp_port=9100,
        audit_path="./a.jsonl",
        log_level="INFO",
        allow_insecure_tunnel=True,
        agent_peer_key="peer",
        web_origin="http://127.0.0.1:5173",
        tunnel_token=None,
    )
    assert settings.harness_enabled is True


def test_runtime_disabled_has_no_engine(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("LOOP_HARNESS_ENABLED", "0")
    monkeypatch.setenv("LOOP_AUTH_MODE", "dev")
    monkeypatch.setenv("LOOP_ALLOW_INSECURE_TUNNEL", "1")
    monkeypatch.setenv("LOOP_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setenv("LOOP_ALLOWED_PEERS_FILE", str(tmp_path / "peers.txt"))
    from loop.runtime import Runtime

    runtime = Runtime.build(load_settings())
    assert runtime.harness_engine is None
    assert runtime.harness_store is None


def test_runtime_openai_uses_env_value(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("LOOP_HARNESS_LLM_PROVIDER", "openai")
    monkeypatch.setenv("LOOP_HARNESS_LLM_BASE_URL", "https://api.ok")
    monkeypatch.setenv("LOOP_HARNESS_LLM_MODEL", "m")
    monkeypatch.setenv("LOOP_HARNESS_LLM_ALLOWED_HOSTS", "api.ok")
    monkeypatch.setenv("LOOP_HARNESS_LLM_KEY_ENV", "LOOP_TEST_HARNESS_KEY")
    monkeypatch.setenv("LOOP_TEST_HARNESS_KEY", "secret")
    monkeypatch.setenv("LOOP_AUTH_MODE", "dev")
    monkeypatch.setenv("LOOP_ALLOW_INSECURE_TUNNEL", "1")
    monkeypatch.setenv("LOOP_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setenv("LOOP_ALLOWED_PEERS_FILE", str(tmp_path / "peers.txt"))
    from loop.runtime import Runtime

    runtime = Runtime.build(load_settings())
    assert runtime.harness_engine is not None
    assert runtime.harness_engine.provider.model == "m"
    assert isinstance(runtime.harness_engine.provider, OpenAICompatibleProvider)
