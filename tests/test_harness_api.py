"""Tests for the harness HTTP surface."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from loop.app import create_api_app
from loop.config import load_settings
from loop.harness.api import _request_from
from loop.harness.components import build_harness
from loop.runtime import Runtime


def _runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, enabled: bool = True) -> Runtime:
    monkeypatch.setenv("LOOP_AUTH_MODE", "dev")
    monkeypatch.setenv("LOOP_ALLOW_INSECURE_TUNNEL", "1")
    monkeypatch.setenv("LOOP_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setenv("LOOP_ALLOWED_PEERS_FILE", str(tmp_path / "peers.txt"))
    monkeypatch.setenv("LOOP_TC_PORT", "19300")
    monkeypatch.setenv("LOOP_API_PORT", "18010")
    monkeypatch.setenv("LOOP_WEB_PORT", "15183")
    monkeypatch.setenv("LOOP_MCP_PORT", "19110")
    monkeypatch.setenv("LOOP_HARNESS_DIR", str(tmp_path / "harness"))
    monkeypatch.setenv("LOOP_HARNESS_ENABLED", "1" if enabled else "0")
    return Runtime.build(load_settings())


def test_optimization_request_uses_operator_settings_as_defaults() -> None:
    settings = load_settings(
        {
            "LOOP_HARNESS_K": "2",
            "LOOP_HARNESS_MODE": "serial",
            "LOOP_HARNESS_ROUNDS": "3",
            "LOOP_HARNESS_THRESHOLD": "0.2",
            "LOOP_HARNESS_MIN_VALID_RATIO": "0.7",
            "LOOP_HARNESS_MAX_METRIC_DROP": "0.1",
            "LOOP_HARNESS_MAX_CONCURRENCY": "7",
        }
    )
    request = _request_from(
        {"task_id": "t", "samples": []}, auto_approve=False, settings=settings
    )
    assert (request.k, request.mode, request.rounds) == (2, "serial", 3)
    assert (request.threshold, request.min_valid_ratio) == (0.2, 0.7)
    assert (request.max_metric_drop, request.max_concurrency) == (0.1, 7)
    assert request.auto_approve is False
    explicit = _request_from(
        {"task_id": "t", "samples": [], "rounds": 1, "mode": "parallel"},
        auto_approve=False,
        settings=settings,
    )
    assert (explicit.rounds, explicit.mode) == (1, "parallel")


def _client(runtime: Runtime) -> TestClient:
    return TestClient(create_api_app(runtime))


def _body() -> dict[str, object]:
    return {
        "task_id": "api-task",
        "category": "ops",
        "samples": [
            {"id": "a", "expected": "problem", "context": "ctx-a"},
            {"id": "b", "expected": "normal"},
        ],
        "auto_approve": True,
    }


def test_status_and_read_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _runtime(tmp_path, monkeypatch)
    with _client(runtime) as client:
        for path in (
            "/api/harness/status",
            "/api/harness/versions",
            "/api/harness/versions/missing",
            "/api/harness/experience",
            "/api/harness/experience?category=ops",
            "/api/harness/runs/missing",
        ):
            assert client.get(path).status_code == 401
        assert client.get("/login").status_code == 200
        status = client.get("/api/harness/status")
        assert status.status_code == 200
        assert status.json()["enabled"] is True
        assert status.json()["versions"] == []
        assert client.get("/api/harness/versions").json() == {"versions": []}
        assert client.get("/api/harness/versions/missing").status_code == 404
        assert client.get("/api/harness/experience").json() == {"entries": []}
        assert client.get("/api/harness/experience?category=ops").json() == {"entries": []}
        assert client.get("/api/harness/runs/missing").status_code == 404


def test_disabled_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _runtime(tmp_path, monkeypatch, enabled=False)
    assert runtime.harness_engine is None
    with _client(runtime) as client:
        assert client.get("/api/harness/status").status_code == 401
        assert client.post("/api/harness/optimize", json=_body()).status_code == 401
        assert client.post("/api/harness/versions/h1/promote").status_code == 401
        assert client.get("/login").status_code == 200
        assert client.get("/api/harness/status").json() == {"enabled": False, "versions": [], "current": None}
        assert client.get("/api/harness/versions").json() == {"versions": []}
        assert client.get("/api/harness/experience").json() == {"entries": []}
        assert client.get("/api/harness/versions/h1").status_code == 503
        assert client.post("/api/harness/optimize", json=_body()).status_code == 503
        assert client.get("/api/harness/runs/anything").status_code == 503
        assert client.post("/api/harness/versions/h1/promote").status_code == 503


def test_optimize_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOOP_HARNESS_AUTO_APPROVE", "1")
    runtime = _runtime(tmp_path, monkeypatch)
    with _client(runtime) as client:
        assert client.post("/api/harness/optimize", json=_body()).status_code == 401
        assert client.get("/login").status_code == 200
        assert client.post("/api/harness/optimize", data="bad").status_code == 400
        assert client.post("/api/harness/optimize", json=[]).status_code == 400
        assert client.post("/api/harness/optimize", json={"task_id": "t"}).status_code == 400
        assert client.post("/api/harness/optimize", json={**_body(), "samples": [{}]}).status_code == 400
        assert client.post("/api/harness/optimize", json={**_body(), "auto_approve": "yes"}).status_code == 400
        bad = client.post("/api/harness/optimize", json={**_body(), "k": 99})
        assert bad.status_code == 400
        assert bad.json()["detail"]["code"] == "HARNESS_INVALID"
        malformed = client.post("/api/harness/optimize", json={**_body(), "k": "abc"})
        assert malformed.status_code == 400
        assert malformed.json()["detail"]["code"] == "HARNESS_INVALID"
        ok = client.post("/api/harness/optimize", json=_body())
        assert ok.status_code == 200
        run_id = ok.json()["run_id"]
        assert client.get(f"/api/harness/runs/{run_id}").status_code == 200
        assert client.get("/api/harness/versions").json()["versions"]


def test_request_body_cannot_enable_auto_approve() -> None:
    from loop.harness.api import _request_from

    body = {"task_id": "t", "samples": [], "auto_approve": True}
    assert _request_from(body, auto_approve=False).auto_approve is False
    assert _request_from(body, auto_approve=True).auto_approve is True


def test_version_detail_and_promote(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _runtime(tmp_path, monkeypatch)
    assert runtime.harness_store is not None
    runtime.harness_store.save_version(build_harness("h-1"))
    with _client(runtime) as client:
        assert client.get("/api/harness/versions/h-1").status_code == 401
        assert client.post("/api/harness/versions/h-1/promote").status_code == 401
        assert client.get("/login").status_code == 200
        detail = client.get("/api/harness/versions/h-1")
        assert detail.status_code == 200
        assert detail.json()["version"] == "h-1"
        promoted = client.post("/api/harness/versions/h-1/promote")
        assert promoted.status_code == 200
        assert promoted.json()["version"] == "h-1"
        assert client.post("/api/harness/versions/missing/promote").status_code == 404
