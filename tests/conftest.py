"""Test fixtures: isolated env vars, temporary audit file and runtime."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("LOOP_AUTH_MODE", "dev")
    monkeypatch.setenv("LOOP_ALLOW_INSECURE_TUNNEL", "1")
    monkeypatch.setenv("LOOP_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setenv("LOOP_ALLOWED_PEERS_FILE", str(tmp_path / "peers.txt"))
    monkeypatch.setenv("LOOP_TAILCAT_PID_FILE", str(tmp_path / "tailcat.pid"))
    # Never accidentally bind tests to a locally downloaded real tailcat binary.
    monkeypatch.setenv("LOOP_TAILCAT_BIN", str(tmp_path / "no-tailcat-here"))
    monkeypatch.setenv("LOOP_TC_PORT", "19200")
    monkeypatch.setenv("LOOP_API_PORT", "18000")
    monkeypatch.setenv("LOOP_WEB_PORT", "15173")
    monkeypatch.setenv("LOOP_MCP_PORT", "19100")
    monkeypatch.setenv("LOOP_AGENT_PEER_KEY", "peer-test-agent")
    monkeypatch.setenv("LOOP_WEB_ORIGIN", "http://127.0.0.1:15173")

    from loop.config import load_settings

    return load_settings()


@pytest.fixture()
def runtime(settings):
    from loop.runtime import Runtime

    return Runtime.build(settings)


@pytest.fixture()
def issued(runtime):
    assert runtime.dev_provider is not None
    return runtime.dev_provider.issue(scopes=("mcp:read",))
