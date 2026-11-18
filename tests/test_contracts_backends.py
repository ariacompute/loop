"""Tests for the storage backend factory and config validation."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from loop.app import create_api_app
from loop.config import load_settings
from loop.contracts.backends import build_storage
from loop.contracts.storage import BACKEND_AGENTMEM, BACKEND_MEMORY, MemoryStorage
from loop.errors import CONFIG_INVALID, LoopError


def test_factory_memory_default(settings):
    bundle, name = build_storage(settings, "alice", env={})
    assert name == BACKEND_MEMORY
    assert isinstance(bundle, MemoryStorage)


def test_factory_postgres_requires_dsn(settings):
    changed = replace(settings, storage_backend="postgres", pg_dsn_env="PG_DSN_X")
    with pytest.raises(LoopError) as exc:
        build_storage(changed, "alice", env={})
    assert exc.value.code == CONFIG_INVALID
    assert "PG_DSN_X" in exc.value.message


def test_factory_postgres_bundle(settings):
    class Cursor:
        def execute(self, sql, params=None):
            return None

        def close(self):
            return None

    class Conn:
        def cursor(self):
            return Cursor()

        def commit(self):
            return None

        def rollback(self):
            return None

        def close(self):
            return None

    changed = replace(settings, storage_backend="postgres", pg_dsn_env="PG_DSN_X")
    bundle, name = build_storage(
        changed, "alice", env={"PG_DSN_X": "fake"}, connection_factory=Conn
    )
    assert name == "postgres"
    assert bundle.knowledge is not None and bundle.graph is not None


def test_factory_agentmem_requires_token(settings):
    changed = replace(settings, storage_backend="agentmem", agentmem_token_env="AM_TOKEN_X")
    with pytest.raises(LoopError) as exc:
        build_storage(changed, "alice", env={})
    assert exc.value.code == CONFIG_INVALID
    assert "AM_TOKEN_X" in exc.value.message


def test_factory_agentmem_bundle(settings):
    changed = replace(settings, storage_backend="agentmem")
    bundle, name = build_storage(
        changed, "alice", env={"LOOP_AGENTMEM_TOKEN": "token"}, transport=object()
    )
    assert name == BACKEND_AGENTMEM
    assert bundle.knowledge is not bundle.graph
    assert bundle.events is not None and bundle.notifier is not None


def test_factory_unknown_backend(settings):
    changed = replace(settings, storage_backend="bogus")
    with pytest.raises(LoopError) as exc:
        build_storage(changed, "alice", env={})
    assert exc.value.code == CONFIG_INVALID


def test_config_storage_defaults(settings):
    assert settings.storage_backend == BACKEND_MEMORY
    assert settings.pg_dsn_env == "LOOP_PG_DSN"
    assert settings.agentmem_token_env == "LOOP_AGENTMEM_TOKEN"
    assert settings.agentmem_top_k == 20


def test_config_rejects_unknown_backend(settings):
    with pytest.raises(LoopError) as exc:
        load_settings(
            {
                "LOOP_AUTH_MODE": "dev",
                "LOOP_STORAGE_BACKEND": "bogus",
                "LOOP_TC_PORT": "9200",
                "LOOP_API_PORT": "8000",
                "LOOP_WEB_PORT": "5173",
                "LOOP_MCP_PORT": "9100",
            }
        )
    assert exc.value.code == CONFIG_INVALID


def test_config_rejects_empty_env_name():
    with pytest.raises(LoopError) as exc:
        load_settings(
            {
                "LOOP_AUTH_MODE": "dev",
                "LOOP_PG_DSN_ENV": "",
                "LOOP_TC_PORT": "9200",
                "LOOP_API_PORT": "8000",
                "LOOP_WEB_PORT": "5173",
                "LOOP_MCP_PORT": "9100",
            }
        )
    assert exc.value.code == CONFIG_INVALID


def test_config_bad_timeout(monkeypatch):
    monkeypatch.setenv("LOOP_AGENTMEM_TIMEOUT", "not-a-number")
    with pytest.raises(LoopError) as exc:
        load_settings()
    assert exc.value.code == CONFIG_INVALID


def test_config_bad_top_k(monkeypatch):
    monkeypatch.setenv("LOOP_AGENTMEM_TOP_K", "101")
    with pytest.raises(LoopError) as exc:
        load_settings()
    assert exc.value.code == CONFIG_INVALID


def test_config_timeout_non_positive(settings):
    with pytest.raises(LoopError) as exc:
        load_settings(
            {
                "LOOP_AUTH_MODE": "dev",
                "LOOP_AGENTMEM_TIMEOUT": "0",
                "LOOP_TC_PORT": "9200",
                "LOOP_API_PORT": "8000",
                "LOOP_WEB_PORT": "5173",
                "LOOP_MCP_PORT": "9100",
            }
        )
    assert exc.value.code == CONFIG_INVALID


def test_status_has_no_secret_fields(runtime):
    app = create_api_app(runtime)
    with TestClient(app) as client:
        body = client.get("/api/status").json()
    dumped = str(body)
    assert "LOOP_PG_DSN" not in dumped
    assert "LOOP_AGENTMEM_TOKEN" not in dumped
