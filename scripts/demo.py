#!/usr/bin/env python
"""API-level end-to-end smoke test: auth -> orchestration -> two gates -> A2UI stream -> revoke / allow-list removal.

Starts a real API + MCP service and a local tunnel on isolated ports, entirely over HTTP/SSE.
No Keycloak is needed (dev auth mode by default), but verification, scope and revocation are real checks.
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
    fail(f"port {port} not ready")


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
    print(f"{CYAN}Loop PoC smoke{RESET}  auth_mode={settings.auth_mode}  tunnel={settings.tc_port}→{settings.mcp_port}")

    mcp_app = create_mcp_app(runtime)
    mcp_config = uvicorn.Config(
        mcp_app, host="127.0.0.1", port=settings.mcp_port, log_level="error"
    )
    threading.Thread(target=_QuietServer(mcp_config).run, daemon=True).start()
    wait_port(settings.mcp_port)

    runtime.start_tunnel()
    if not runtime.tunnel.health():
        fail("tunnel not ready")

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
                fail(f"/login expected 303, got {login.status_code}")
            status = client.get("/api/status").json()
            if not status["auth"]["authenticated"]:
                fail("still unauthenticated after login")
            ok(f"auth: subject={status['auth']['subject']} scopes={status['auth']['scopes']}")

            def round_trip(intent: str) -> list[tuple[str, dict]]:
                created = client.post("/api/intent", json={"intent": intent}).json()
                with client.stream("GET", created["stream_url"]) as response:
                    return consume(response)

            events = round_trip("Collect one resource metric")
            names = [name for name, _ in events]
            for expected in ("a2ui.createSurface", "a2ui.updateDataModel", "a2ui.updateComponents"):
                if expected not in names:
                    fail(f"did not receive {expected}: {names}")
            surfaces = [
                data["createSurface"]["surfaceId"]
                for name, data in events
                if name == "a2ui.createSurface"
            ]
            if "main" not in surfaces or "insights" not in surfaces:
                fail(f"expected main + insights surfaces: {surfaces}")
            done = [data for name, data in events if name == "done"]
            if not done or not done[-1].get("ok"):
                fail(f"first orchestration round failed: {done}")
            ok(
                f"orchestration + two gates + v0.9 render: {len(events)} events, "
                f"surfaces={surfaces}, done={done[-1]}"
            )

            denied = round_trip("Write a note as a demo")
            denied_done = [data for name, data in denied if name == "done"]
            if not denied_done or denied_done[-1].get("reason_code") != "SCOPE_DENIED":
                fail(f"unauthorized write not rejected: {denied_done}")
            ok("privilege escalation blocked: mcp:read token calling write tool rejected (SCOPE_DENIED)")

            client.post("/api/revoke")
            revoked = round_trip("Collect metrics again")
            revoked_done = [data for name, data in revoked if name == "done"]
            if not revoked_done or revoked_done[-1].get("reason_code") != "TOKEN_REVOKED":
                fail(f"still accessible after revocation: {revoked_done}")
            ok("revocation effective: resource access rejected after token revocation (TOKEN_REVOKED)")

            client.get("/login", follow_redirects=False)
            client.post("/api/peers/remove")
            removed = round_trip("Collect one resource metric")
            removed_done = [data for name, data in removed if name == "done"]
            if not removed_done or removed_done[-1].get("reason_code") != "PEER_NOT_ALLOWED":
                fail(f"still accessible after peer removed from allow-list: {removed_done}")
            ok("network gate effective: access rejected after peer removed from allow-list (PEER_NOT_ALLOWED)")

            health = client.get("/healthz").json()
            ok(f"health check: ok={health['ok']} uptime={health['uptime_s']}s")
    finally:
        runtime.stop_tunnel()

    print(f"\n{GREEN}All passed: {PASSED} assertions{RESET}  audit: {Path(settings.audit_path).name}")


if __name__ == "__main__":
    main()
