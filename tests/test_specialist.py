"""SpecialistAgent error paths when the resource endpoint misbehaves or skill is unknown."""

from __future__ import annotations

import httpx

from loop.a2a.cards import AgentCard, AgentSkill
from loop.a2a.specialist import SpecialistAgent
from loop.errors import MCP_UNREACHABLE


def _specialist(runtime, client) -> SpecialistAgent:
    return SpecialistAgent(
        runtime.specialist_card,
        mcp_url=runtime.mcp_url,
        peer_key=runtime.settings.agent_peer_key,
        http_client=client,
        tunnel_token="tunnel-xyz",
    )


async def test_undeclared_skill_denied(runtime) -> None:
    spec = _specialist(runtime, None)
    result = await spec.run(
        AgentSkill(id="loop.unknown", name="u", description="d"),
        "intent",
        "bearer",
    )
    assert result.ok is False
    assert result.reason_code == "CAPABILITY_DENIED"


async def test_mcp_http_error(runtime) -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(500))
    async with httpx.AsyncClient(transport=transport) as client:
        spec = _specialist(runtime, client)
        result = await spec.run(
            AgentSkill(id="read_metrics", name="m", description="d"),
            "intent",
            "bearer",
        )
    assert result.reason_code == "MCP_HTTP_ERROR"


async def test_mcp_bad_response(runtime) -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=b"not json"))
    async with httpx.AsyncClient(transport=transport) as client:
        spec = _specialist(runtime, client)
        result = await spec.run(
            AgentSkill(id="read_metrics", name="m", description="d"),
            "intent",
            "bearer",
        )
    assert result.reason_code == "MCP_BAD_RESPONSE"


async def test_specialist_card_is_valid(runtime) -> None:
    assert isinstance(runtime.specialist_card, AgentCard)
    assert runtime.specialist_card.skills


async def test_mcp_unreachable(runtime) -> None:
    def boom(request):  # type: ignore[no-untyped-def]
        raise httpx.ConnectError("tunnel down")

    async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as client:
        spec = _specialist(runtime, client)
        result = await spec.run(
            AgentSkill(id="read_metrics", name="m", description="d"),
            "intent",
            "bearer",
        )
    assert result.ok is False
    assert result.reason_code == "MCP_UNREACHABLE"
    assert "ConnectError" not in result.message
    assert MCP_UNREACHABLE in result.message


async def test_specialist_without_tunnel_token_omits_header(runtime) -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.headers)
        return httpx.Response(200, json={"result": {"structuredContent": {"ok": True}}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        spec = SpecialistAgent(
            runtime.specialist_card,
            mcp_url=runtime.mcp_url,
            peer_key=runtime.settings.agent_peer_key,
            http_client=client,
            tunnel_token=None,
        )
        result = await spec.run(
            AgentSkill(id="read_metrics", name="m", description="d"), "intent", "bearer"
        )
    assert result.ok is True
    assert "x-loop-tunnel-token" not in seen


async def test_specialist_non_object_json_yields_empty_payload(runtime) -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=["unstructured"]))
    async with httpx.AsyncClient(transport=transport) as client:
        spec = _specialist(runtime, client)
        result = await spec.run(
            AgentSkill(id="read_metrics", name="m", description="d"), "intent", "bearer"
        )
    assert result.ok is True
    assert result.payload == {}


async def test_specialist_closes_owned_client(runtime, monkeypatch) -> None:
    closed = False

    class _FakeClient:
        def __init__(self, *a, **k) -> None:  # type: ignore[no-untyped-def]
            pass

        async def post(self, *a, **k):  # type: ignore[no-untyped-def]
            return httpx.Response(200, json={"result": {"structuredContent": {"ok": True}}})

        async def aclose(self) -> None:
            nonlocal closed
            closed = True

    monkeypatch.setattr("loop.a2a.specialist.httpx.AsyncClient", _FakeClient)
    spec = SpecialistAgent(
        runtime.specialist_card,
        mcp_url=runtime.mcp_url,
        peer_key=runtime.settings.agent_peer_key,
        tunnel_token="tunnel-xyz",
    )
    result = await spec.run(
        AgentSkill(id="read_metrics", name="m", description="d"),
        "intent",
        "bearer",
    )
    assert result.ok is True
    assert result.payload == {"ok": True}
    assert closed is True
