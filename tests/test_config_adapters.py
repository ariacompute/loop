"""Configuration for external system adapters."""

from __future__ import annotations

import pytest

from loop.config import _parse_hosts, load_settings
from loop.errors import CONFIG_INVALID, LoopError


BASE = {
    "LOOP_AUTH_MODE": "dev",
    "LOOP_ALLOW_INSECURE_TUNNEL": "1",
    "LOOP_AUDIT_PATH": "/tmp/audit-adapters.jsonl",
    "LOOP_ALLOWED_PEERS_FILE": "/tmp/peers-adapters.txt",
}


def _load(env=None):
    return load_settings({**BASE, **(env or {})})


def test_host_parsing():
    assert _parse_hosts("Monitor.Example.com, tickets.example.com") == (
        "monitor.example.com",
        "tickets.example.com",
    )
    with pytest.raises(LoopError) as captured:
        _parse_hosts("https://host.example.com")
    assert captured.value.code == CONFIG_INVALID


def test_adapter_config_defaults():
    settings = _load()
    assert settings.plugin_pack == ""
    assert settings.egress_allowed_hosts == ()
    assert settings.adapter_timeout == 5.0


def test_adapter_config_reads_values():
    settings = _load(
        {
            "LOOP_PLUGIN_PACK": "integrations",
            "LOOP_EGRESS_ALLOWED_HOSTS": "monitor.example.com",
            "LOOP_ADAPTER_TIMEOUT": "2.5",
        }
    )
    assert settings.plugin_pack == "integrations"
    assert settings.egress_allowed_hosts == ("monitor.example.com",)
    assert settings.adapter_timeout == 2.5


def test_adapter_timeout_validation():
    with pytest.raises(LoopError) as captured:
        _load({"LOOP_ADAPTER_TIMEOUT": "0"})
    assert captured.value.code == CONFIG_INVALID


def test_plugin_pack_validation():
    with pytest.raises(LoopError) as captured:
        _load({"LOOP_PLUGIN_PACK": "unknown"})
    assert captured.value.code == CONFIG_INVALID


def test_url_without_egress_allowlist_fails_closed():
    with pytest.raises(LoopError) as captured:
        _load({"LOOP_INT_MONITOR_URL": "https://monitor.example.com/v1"})
    assert captured.value.code == CONFIG_INVALID

    settings = _load(
        {
            "LOOP_INT_MONITOR_URL": "https://monitor.example.com/v1",
            "LOOP_EGRESS_ALLOWED_HOSTS": "monitor.example.com",
        }
    )
    assert settings.egress_allowed_hosts == ("monitor.example.com",)
