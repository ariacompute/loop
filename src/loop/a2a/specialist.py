"""Minimal specialist agent: calls MCP resources over the tunnel with a token.

It does not decide authorization itself — it only carries the peer identity and access token;
the resource-side Guard makes the two-gate decision.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..errors import MCP_BAD_RESPONSE, MCP_ERROR, MCP_HTTP_ERROR, MCP_UNREACHABLE
from .cards import AgentCard, AgentSkill

_IDS = itertools.count(1)


@dataclass(frozen=True)
class SpecialistResult:
    ok: bool
    tool: str
    payload: dict[str, Any] = field(default_factory=dict)
    reason_code: str = "OK"
    message: str = ""


class SpecialistAgent:
    def __init__(
        self,
        card: AgentCard,
        *,
        mcp_url: str,
        peer_key: str,
        tunnel_token: str | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.card = card
        self.mcp_url = mcp_url
        self.peer_key = peer_key
        self.tunnel_token = tunnel_token
        self._http = http_client

    def _headers(self, token: str) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Loop-Peer-Key": self.peer_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.tunnel_token:
            headers["X-Loop-Tunnel-Token"] = self.tunnel_token
        return headers

    async def run(self, skill: AgentSkill, intent: str, token: str) -> SpecialistResult:
        if skill.id == "read_metrics":
            tool = "loop.read_metrics"
            arguments: dict[str, Any] = {}
        elif skill.id == "write_note":
            tool = "loop.write_note"
            arguments = {"note": (intent or "ops note").strip()[:280]}
        else:
            return SpecialistResult(
                ok=False,
                tool="-",
                reason_code="CAPABILITY_DENIED",
                message=f"Specialist has not declared skill {skill.id}",
            )

        body = {
            "jsonrpc": "2.0",
            "id": next(_IDS),
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        }

        owns_client = self._http is None
        client = self._http or httpx.AsyncClient(timeout=10.0)
        try:
            response = await client.post(self.mcp_url, json=body, headers=self._headers(token))
        except httpx.HTTPError:
            return SpecialistResult(
                ok=False,
                tool=tool,
                reason_code=MCP_UNREACHABLE,
                # Exception class names vary with the transport failure mode
                # (ReadError / ReadTimeout / ...) and must not leak into the UI.
                message=f"Tunnel or resource endpoint unreachable ({MCP_UNREACHABLE})",
            )
        finally:
            if owns_client:
                await client.aclose()

        if response.status_code != 200:
            return SpecialistResult(
                ok=False,
                tool=tool,
                reason_code=MCP_HTTP_ERROR,
                message=f"Resource endpoint returned HTTP {response.status_code}",
            )

        try:
            data = response.json()
        except ValueError:
            return SpecialistResult(
                ok=False, tool=tool, reason_code=MCP_BAD_RESPONSE, message="Resource endpoint response is not JSON"
            )

        if isinstance(data, dict) and data.get("error"):
            error = data["error"]
            detail = error.get("data") or {}
            return SpecialistResult(
                ok=False,
                tool=tool,
                reason_code=str(detail.get("reason_code", MCP_ERROR)),
                message=str(error.get("message", "Resource access denied")),
            )

        structured = {}
        if isinstance(data, dict):
            structured = (data.get("result") or {}).get("structuredContent") or {}
        return SpecialistResult(ok=True, tool=tool, payload=structured)
