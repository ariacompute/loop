"""Tests for platform wiring: config, app_platform, AG-UI/A2UI helpers, new routes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from loop.app import create_api_app
from loop.app_platform import get_answer, put_answer
from loop.components.envelope import assemble_envelope
from loop.config import load_settings
from loop.plugins.manifest import REQUIRED_GATES


def test_platform_settings_defaults():
    settings = load_settings(
        {
            "LOOP_AUTH_MODE": "dev",
            "LOOP_ALLOW_INSECURE_TUNNEL": "1",
            "LOOP_TC_PORT": "19201",
            "LOOP_API_PORT": "18001",
            "LOOP_MCP_PORT": "19101",
            "LOOP_WEB_PORT": "15174",
            "LOOP_AUDIT_PATH": "/tmp/audit-platform.jsonl",
            "LOOP_ALLOWED_PEERS_FILE": "/tmp/peers-platform.txt",
        }
    )
    assert settings.plugins_dir == "./plugins"
    assert settings.screen_port == 4173


def test_app_platform_answer_helpers(runtime):
    assert get_answer(runtime, "missing") is None
    answer = assemble_envelope(answer_id="ans-1", result={"text": "x", "confidence": 0.9})
    put_answer(runtime, answer)
    assert get_answer(runtime, "ans-1") is answer
    runtime.answers = None
    put_answer(runtime, answer)
    assert get_answer(runtime, "ans-1") is answer


def _manifest():
    return {
        "id": "ext-integrations",
        "display_name": "外部系统",
        "required_scopes": ["mcp:read"],
        "skills": [{"id": "ops.fault-detect", "required_scope": "mcp:read"}],
        "gates": list(REQUIRED_GATES),
    }


def test_new_routes_without_session(runtime):
    client = TestClient(create_api_app(runtime))
    for path in (
        "/api/plugins",
        "/api/assets",
        "/api/graph/query?source=A",
        "/api/ai-answers/nope",
        "/api/inspection/templates",
        "/api/knowledge/stale",
        "/api/cards",
        "/api/cards.merged",
        "/api/catalog",
        "/api/audit",
    ):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/plugins", json=_manifest()).status_code == 401
    assert client.post("/api/assets/import", json={"rows": []}).status_code == 401
    assert client.post("/api/plugins/ext-integrations/unload").status_code == 401

    client.get("/login", follow_redirects=False)
    assert client.get("/api/plugins").json() == {"plugins": []}
    assert client.get("/api/assets").json() == {"assets": []}
    assert client.get("/api/graph/query", params={"source": "A"}).json() == {"edges": []}
    assert client.get("/api/ai-answers/nope").status_code == 404
    assert client.get("/api/inspection/templates").json() == {"templates": []}
    assert client.get("/api/knowledge/stale").json() == {"stale": []}
    assert "merged" in client.get("/api/cards").json()


def test_register_and_unload_plugin_route(runtime):
    client = TestClient(create_api_app(runtime))
    client.get("/login", follow_redirects=False)
    response = client.post("/api/plugins", json=_manifest())
    assert response.status_code == 200
    assert response.json()["status"] == "registered"
    assert len(client.get("/api/plugins").json()["plugins"]) == 1

    bad = client.post("/api/plugins", content="not json", headers={"content-type": "application/json"})
    assert bad.status_code == 400
    invalid = client.post("/api/plugins", json={"id": "", "gates": []})
    assert invalid.status_code in (400, 422)

    unloaded = client.post("/api/plugins/ext-integrations/unload")
    assert unloaded.json()["status"] == "unloaded"
    assert client.post("/api/plugins/ext-integrations/unload").status_code == 400
    assert client.post("/api/plugins/missing/unload").status_code == 400


def test_register_plugin_registry_unavailable(runtime):
    client = TestClient(create_api_app(runtime))
    client.get("/login", follow_redirects=False)
    runtime.plugins = None
    assert client.post("/api/plugins", json=_manifest()).status_code == 503
    assert client.post("/api/plugins/x/unload").status_code == 503


def test_assets_import_route(runtime):
    client = TestClient(create_api_app(runtime))
    client.get("/login", follow_redirects=False)
    runtime.ledger.kinds.add("compute")
    result = client.post(
        "/api/assets/import",
        json={"rows": [{"id": "a1", "kind": "compute", "name": "gpu"}]},
    )
    assert result.json()["imported"] == 1
    assert len(client.get("/api/assets", params={"kind": "compute"}).json()["assets"]) == 1
    runtime.ledger = None
    assert client.post("/api/assets/import", json={"rows": []}).status_code == 503
    assert client.get("/api/assets").json() == {"assets": []}


def test_none_fallback_routes_and_platform_helpers(runtime):
    from loop.app_platform import inspection_service

    client = TestClient(create_api_app(runtime))
    client.get("/login", follow_redirects=False)
    runtime.plugins = None
    assert client.get("/api/plugins").json() == {"plugins": []}
    assert "merged" not in client.get("/api/cards.merged").json()
    assert client.get("/api/cards.merged").json()["card"]["skills"]
    runtime.answers = None
    assert get_answer(runtime, "anything") is None
    runtime.answers = {}
    runtime.knowledge = None
    assert client.get("/api/knowledge/stale").json() == {"stale": []}
    runtime.graph = None
    assert client.get("/api/graph/query", params={"source": "A"}).json() == {"edges": []}

    client.get("/login", follow_redirects=False)
    bad = client.post("/api/assets/import", content="not json", headers={"content-type": "application/json"})
    assert bad.status_code == 400

    answer = assemble_envelope(answer_id="ans-a", result={"text": "x", "confidence": 0.9})
    put_answer(runtime, answer)
    assert client.get("/api/ai-answers/ans-a").status_code == 200

    runtime.inspections = None
    assert inspection_service(runtime).templates() == ()


def test_envelope_and_gate_agui_helpers(runtime):
    import asyncio

    from loop.agui.events import AguiEventAdapter

    events: list = []

    async def emit(event):
        events.append(event)

    adapter = AguiEventAdapter(thread_id="t", run_id="r", emit=emit)
    answer = assemble_envelope(answer_id="a1", result={"text": "x", "confidence": 0.9})
    asyncio.run(adapter.envelope(answer))
    asyncio.run(adapter.gate("before_dispatch", passed=True))
    names = [getattr(e, "name", None) for e in events]
    assert "loop:envelope" in names
    assert "loop:gate" in names
    assert any(getattr(e, "type", None) is not None for e in events)

    # dict fallback branch
    asyncio.run(adapter.envelope(answer.to_dict()))
    assert sum(1 for e in events if getattr(e, "name", None) == "loop:envelope") == 2


def test_four_element_a2ui_surface():
    from loop.a2ui import four_element, validate_messages

    answer = assemble_envelope(
        answer_id="a1",
        result={"text": "root cause", "confidence": 0.5, "degraded": True},
    )
    messages = four_element(answer)
    validated = validate_messages(messages)
    assert validated[0]["createSurface"]["surfaceId"] == "answer"
    dumped = str(validated)
    assert "AI 生成" in dumped
    assert "降级" in dumped


def test_four_element_with_dict_and_no_flags():
    from loop.a2ui import four_element

    messages = four_element(
        {
            "answer_id": "a",
            "conclusion": {"text": "x"},
            "confidence": 0.9,
            "generated": False,
        }
    )
    assert "人工" in str(messages)
