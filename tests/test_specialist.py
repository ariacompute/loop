"""SpecialistAgent error paths when the resource endpoint misbehaves or skill is unknown."""

from __future__ import annotations

import httpx

from loop.a2a.cards import AgentCard, AgentSkill
from loop.a2a.specialist import SpecialistAgent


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
