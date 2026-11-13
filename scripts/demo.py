#!/usr/bin/env python
"""API 级端到端冒烟：授权 → 编排 → 双门 → A2UI 流 → 撤销 / 白名单移除。

在独立端口上拉起真实的 API + MCP 服务与本地隧道，全程走 HTTP/SSE。
无需 Keycloak（默认 dev 授权模式），但验签、scope、撤销均为真实判定。
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("LOOP_AUTH_MODE", "dev")
os.environ.setdefault("LOOP_ALLOW_INSECURE_TUNNEL", "1")
os.environ.setdefault("LOOP_AUDIT_PATH", str(ROOT / "artifacts" / "demo-audit.jsonl"))
os.environ.setdefault("LOOP_ALLOWED_PEERS_FILE", str(ROOT / "keys" / "demo_peers.txt"))
os.environ.setdefault("LOOP_API_PORT", "18001")
os.environ.setdefault("LOOP_MCP_PORT", "19101")
os.environ.setdefault("LOOP_TC_PORT", "19201")
os.environ.setdefault("LOOP_WEB_PORT", "15174")
os.environ.setdefault("LOOP_WEB_ORIGIN", "http://127.0.0.1:15174")
os.environ.setdefault("LOOP_AGENT_PEER_KEY", "peer-demo-agent")

from loop.app import _QuietServer, create_api_app, create_mcp_app  # noqa: E402
from loop.config import load_settings  # noqa: E402
from loop.runtime import Runtime  # noqa: E402

GREEN = "\033[32m"
RED = "\033[31m"
CYAN = "\033[36m"
RESET = "\033[0m"

PASSED = 0


def ok(message: str) -> None:
    global PASSED
    PASSED += 1
    print(f"{GREEN}✓{RESET} {message}")


def fail(message: str) -> None:
    print(f"{RED}✗ {message}{RESET}")
    raise SystemExit(1)


def wait_port(port: int, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket() as sock:
            sock.settimeout(0.2)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.05)
    fail(f"端口 {port} 未就绪")


def consume(response: httpx.Response) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    current = None
    for line in response.iter_lines():
        if line.startswith("event: "):
            current = line[len("event: ") :].strip()
        elif line.startswith("data: ") and current:
            try:
                data = json.loads(line[len("data: ") :])
            except json.JSONDecodeError:
                data = {"raw": line[len("data: ") :]}
            events.append((current, data))
            if current == "done":
                break
    return events


def main() -> None:
    settings = load_settings()
    runtime = Runtime.build(settings)
    print(f"{CYAN}Loop PoC 冒烟{RESET}  授权模式={settings.auth_mode}  隧道={settings.tc_port}→{settings.mcp_port}")

    mcp_app = create_mcp_app(runtime)
    mcp_config = uvicorn.Config(
        mcp_app, host="127.0.0.1", port=settings.mcp_port, log_level="error"
    )
    threading.Thread(target=_QuietServer(mcp_config).run, daemon=True).start()
    wait_port(settings.mcp_port)

    runtime.start_tunnel()
    if not runtime.tunnel.health():
        fail("隧道未就绪")

    api_app = create_api_app(runtime)
    api_config = uvicorn.Config(
        api_app, host="127.0.0.1", port=settings.api_port, log_level="error"
    )
    threading.Thread(target=_QuietServer(api_config).run, daemon=True).start()
    wait_port(settings.api_port)

    base = f"http://127.0.0.1:{settings.api_port}"
    try:
        with httpx.Client(base_url=base, timeout=20.0) as client:
            login = client.get("/login", follow_redirects=False)
            if login.status_code != 303:
                fail(f"/login 期望 303，实际 {login.status_code}")
            status = client.get("/api/status").json()
            if not status["auth"]["authenticated"]:
                fail("登录后仍未认证")
            ok(f"授权：subject={status['auth']['subject']} scopes={status['auth']['scopes']}")

            def round_trip(intent: str) -> list[tuple[str, dict]]:
                created = client.post("/api/intent", json={"intent": intent}).json()
                with client.stream("GET", created["stream_url"]) as response:
                    return consume(response)

            events = round_trip("采集一次资源指标")
            names = [name for name, _ in events]
            if "a2ui.create" not in names:
                fail(f"未收到 a2ui.create：{names}")
            done = [data for name, data in events if name == "done"]
            if not done or not done[-1].get("ok"):
                fail(f"首轮编排失败：{done}")
            ok(f"编排+双门+渲染：{len(events)} 个事件，done={done[-1]}")

            denied = round_trip("写一条运维备注")
            denied_done = [data for name, data in denied if name == "done"]
            if not denied_done or denied_done[-1].get("reason_code") != "SCOPE_DENIED":
                fail(f"越权写入未被拒绝：{denied_done}")
            ok("越权拦截：mcp:read 令牌调用写入工具被拒（SCOPE_DENIED）")

            client.post("/api/revoke")
            revoked = round_trip("再次采集指标")
            revoked_done = [data for name, data in revoked if name == "done"]
            if not revoked_done or revoked_done[-1].get("reason_code") != "TOKEN_REVOKED":
                fail(f"撤销后仍可访问：{revoked_done}")
            ok("撤销生效：令牌撤销后资源访问被拒（TOKEN_REVOKED）")

            client.get("/login", follow_redirects=False)
            client.post("/api/peers/remove")
            removed = round_trip("采集一次资源指标")
            removed_done = [data for name, data in removed if name == "done"]
            if not removed_done or removed_done[-1].get("reason_code") != "PEER_NOT_ALLOWED":
                fail(f"公钥移出白名单后仍可访问：{removed_done}")
            ok("网络门生效：peer 移出白名单后访问被拒（PEER_NOT_ALLOWED）")

            health = client.get("/healthz").json()
            ok(f"健康检查：ok={health['ok']} uptime={health['uptime_s']}s")
    finally:
        runtime.stop_tunnel()

    print(f"\n{GREEN}全部通过：{PASSED} 项断言{RESET}  审计：{Path(settings.audit_path).name}")


if __name__ == "__main__":
    main()
