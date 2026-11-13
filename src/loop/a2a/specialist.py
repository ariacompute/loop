"""最小专家智能体：经隧道携令牌调用 MCP 资源。

它自身不决定权限——只负责带上 peer 身份与访问令牌，
由资源侧 Guard 做双门判定。
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

import httpx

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
            arguments = {"note": (intent or "运维备注").strip()[:280]}
        else:
            return SpecialistResult(
                ok=False,
                tool="-",
                reason_code="CAPABILITY_DENIED",
                message=f"专家未声明技能 {skill.id}",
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
        except httpx.HTTPError as exc:
            return SpecialistResult(
                ok=False,
                tool=tool,
                reason_code="MCP_UNREACHABLE",
                message=f"隧道或资源端点不可达：{exc.__class__.__name__}",
            )
        finally:
            if owns_client:
                await client.aclose()

        if response.status_code != 200:
            return SpecialistResult(
                ok=False,
                tool=tool,
                reason_code="MCP_HTTP_ERROR",
                message=f"资源端点返回 HTTP {response.status_code}",
            )

        try:
            data = response.json()
        except ValueError:
            return SpecialistResult(
                ok=False, tool=tool, reason_code="MCP_BAD_RESPONSE", message="资源端点响应非 JSON"
            )

        if isinstance(data, dict) and data.get("error"):
            error = data["error"]
            detail = error.get("data") or {}
            return SpecialistResult(
                ok=False,
                tool=tool,
                reason_code=str(detail.get("reason_code", "MCP_ERROR")),
                message=str(error.get("message", "资源访问被拒绝")),
            )

        structured = {}
        if isinstance(data, dict):
            structured = (data.get("result") or {}).get("structuredContent") or {}
        return SpecialistResult(ok=True, tool=tool, payload=structured)
