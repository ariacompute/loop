"""FastAPI composition: OAuth callback, AG-UI 1.0 run stream, health, revocation and MCP service."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .a2a import orchestrator_card, specialist_card
from .agui.runtime import AguiRuntime
from .agui.server import create_router as create_agui_router
from .a2ui import describe, mcp_tool_surface
from .mcp.server import TOOLS, _execute as mcp_execute, public_tool
from .audit import fingerprint, redact
from .config import load_settings
from .contracts.storage import request_subject
from .errors import (
    AUTH_REJECTED,
    GATE_REQUIRED,
    MCP_METHOD_INVALID,
    NO_CODE,
    NONCE_MISMATCH,
    SESSION_MISSING,
    STATE_MISMATCH,
    TAILCAT_MISSING,
    LoopError,
)
from .harness.api import create_router as create_harness_router
from .mcp import create_router
from .oauth import OAuthClient, new_pkce_pair, TokenSet
from .oauth.pkce import generate_nonce, generate_state, verify_state
from .runtime import Runtime
from .session import PendingAuth, SessionState

COOKIE_NAME = "loop_session"
RESOURCE_TOOL = {"a2ui://loop/read-metrics": "loop.read_metrics"}
log = logging.getLogger("loop.app")


def _redact_audit_task_id(value: object) -> str:
    """Fingerprint a raw task id once; keep already-fingerprinted values stable."""
    text = str(value)
    if len(text) == 8 and all(char in "0123456789abcdef" for char in text):
        return text
    return fingerprint(text)


def _session_of(runtime: Runtime, request: Request) -> SessionState | None:
    session = runtime.sessions.get(request.cookies.get(COOKIE_NAME))
    if session is None or session.revoked or session.is_expired():
        return None
    return session


def _require_session(runtime: Runtime, request: Request) -> SessionState:
    session = _session_of(runtime, request)
    if session is None:
        raise HTTPException(status_code=401, detail={"code": SESSION_MISSING, "message": "Not authenticated"})
    return session


def _ops_snapshot(runtime: Runtime) -> dict[str, Any]:
    """Derive ops-screen metrics from live assets and layer health (no mock data)."""
    assets = runtime.ledger.list() if runtime.ledger is not None else ()
    def count(kind: str) -> int:
        return sum(1 for asset in assets if asset.kind == kind)
    layers = runtime.layer_health()
    healthy = sum(1 for layer in layers.values() if bool(layer.get("ok")))
    compute = round(100 * healthy / len(layers)) if layers else 0
    kinds = sorted({asset.kind for asset in assets})
    return {
        "racks": count("rack"),
        "gpus": count("gpu"),
        "compute": compute,
        "queues": count("queue"),
        "alerts": len(layers) - healthy,
        "businessLines": [
            {"name": kind, "health": compute if layers else 0} for kind in kinds
        ] or [{"name": "loop", "health": compute}],
        "source": "api/status",
    }


def create_api_app(runtime: Runtime) -> FastAPI:
    settings = runtime.settings
    app = FastAPI(title="Loop Security PoC", version="0.1.0")
    app.state.runtime = runtime
    app.state.agui = AguiRuntime(runtime)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            settings.web_origin,
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            f"http://127.0.0.1:{settings.screen_port}",
            f"http://localhost:{settings.screen_port}",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def bind_request_subject(request: Request, call_next):
        session = _session_of(runtime, request)
        with request_subject(session.subject if session else ""):
            return await call_next(request)

    # ---- health and status ----
    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        layers = runtime.layer_health()
        ok = all(bool(layer.get("ok")) for layer in layers.values())  # type: ignore[union-attr]
        return {"ok": ok, "uptime_s": round(time.time() - runtime.started_at, 1), "layers": layers}

    @app.get("/api/status")
    async def status(request: Request) -> dict[str, Any]:
        session = _session_of(runtime, request)
        raw_session = runtime.sessions.get(request.cookies.get(COOKIE_NAME))
        peers = runtime.guard.allowed_peers
        return {
            "auth": {
                "mode": settings.auth_mode,
                "authenticated": session is not None,
                "subject": redact(raw_session.subject, "subject") if raw_session else None,
                "scopes": list(raw_session.scopes) if raw_session else [],
                "token": redact(session.access_token, "token") if session else None,
                "expires_at": raw_session.expires_at if raw_session else None,
                "revoked": bool(raw_session and raw_session.revoked),
                "required_scope": settings.required_scope,
            },
            "network": {
                **runtime.tunnel.status(),
                "peer": redact(settings.agent_peer_key, "peer"),
                "allowed_peers": len(peers),
                "allowed_peer_subjects": [redact(p, "peer") for p in peers],
            },
            "layers": runtime.layer_health(),
            "ops": _ops_snapshot(runtime),
            "cards": {
                "orchestrator": runtime.orchestrator_card.to_dict(),
                "specialist": runtime.specialist_card.to_dict(),
            },
        }

    @app.get("/api/catalog")
    async def catalog(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        catalog_snapshot = describe()
        return {
            "a2ui": catalog_snapshot,
            "components": catalog_snapshot["components"],
            "agui": {
                "version": "1.0",
                "transport": "http-sse",
                "endpoint": "/api/agui/run",
                "events": [
                    "RUN_STARTED", "RUN_FINISHED", "RUN_ERROR", "STEP_STARTED", "STEP_FINISHED",
                    "TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END",
                    "TOOL_CALL_START", "TOOL_CALL_ARGS", "TOOL_CALL_END", "TOOL_CALL_RESULT",
                    "STATE_SNAPSHOT", "STATE_DELTA", "ACTIVITY_SNAPSHOT", "ACTIVITY_DELTA",
                    "REASONING_START", "REASONING_MESSAGE_START", "REASONING_MESSAGE_CONTENT",
                    "REASONING_MESSAGE_END", "REASONING_END", "SUBAGENT_STARTED",
                    "SUBAGENT_FINISHED", "SUBAGENT_ERROR", "CUSTOM", "RAW",
                ],
                "customEvents": [
                    "loop:a2ui",
                    "loop:audit",
                    "loop:done",
                    "loop:envelope",
                    "loop:gate",
                ],
            },
        }

    @app.get("/api/audit")
    async def audit_tail(request: Request, limit: int = 120) -> dict[str, Any]:
        _require_session(runtime, request)
        records = runtime.audit.recent(max(1, min(limit, 300)))
        events: list[dict[str, Any]] = []
        for record in records:
            event = record.to_dict()
            detail = event.get("detail")
            # Gate task ids are decision capabilities: never expose them through
            # the audit read path, even if a future producer forgets to redact.
            if isinstance(detail, dict) and "task_id" in detail:
                detail["task_id"] = _redact_audit_task_id(detail["task_id"])
            events.append(event)
        return {"events": events}

    def _merged_card():
        if runtime.plugins is None:
            return runtime.orchestrator_card
        return runtime.plugins.merge_card(runtime.orchestrator_card)

    @app.get("/api/cards")
    async def cards(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        merged = _merged_card()
        return {
            "orchestrator": runtime.orchestrator_card.to_dict(),
            "specialist": specialist_card().to_dict(),
            "peer_orchestrator": orchestrator_card().to_dict(),
            "merged": merged.to_dict(),
        }

    @app.get("/api/cards.merged")
    async def cards_merged(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        return {"card": _merged_card().to_dict()}

    # ---- platform: plugins / components / contracts ----
    @app.get("/api/plugins")
    async def plugins(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        if runtime.plugins is None:
            return {"plugins": []}
        return {"plugins": [p.manifest.model_dump(mode="json") for p in runtime.plugins.all()]}

    @app.post("/api/plugins")
    async def register_plugin(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail={"code": "PLUGIN_INVALID", "message": "invalid JSON"}) from exc
        if runtime.plugins is None:
            raise HTTPException(status_code=503, detail={"code": "PLUGIN_NOT_FOUND", "message": "plugin registry unavailable"})
        try:
            plugin = runtime.plugins.register(body)
        except LoopError as exc:
            raise HTTPException(status_code=exc.http_status, detail=exc.to_payload()) from exc
        runtime.audit.record("plugin", "register", "allow", plugin.id, "OK")
        return {"id": plugin.id, "status": "registered"}

    @app.post("/api/plugins/{plugin_id}/unload")
    async def unload_plugin(plugin_id: str, request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        if runtime.plugins is None:
            raise HTTPException(status_code=503, detail={"code": "PLUGIN_NOT_FOUND", "message": "plugin registry unavailable"})
        try:
            runtime.plugins.unload(plugin_id)
        except LoopError as exc:
            raise HTTPException(status_code=exc.http_status, detail=exc.to_payload()) from exc
        return {"id": plugin_id, "status": "unloaded"}

    @app.get("/api/assets")
    async def assets(request: Request, kind: str = "") -> dict[str, Any]:
        _require_session(runtime, request)
        if runtime.ledger is None:
            return {"assets": []}
        return {"assets": [a.to_dict() for a in runtime.ledger.list(kind)]}

    @app.post("/api/assets/import")
    async def import_assets(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        if runtime.ledger is None:
            raise HTTPException(status_code=503, detail={"code": "LEDGER_INVALID", "message": "ledger unavailable"})
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail={"code": "LEDGER_INVALID", "message": "invalid JSON"}) from exc
        rows = body.get("rows", []) if isinstance(body, dict) else []
        return runtime.ledger.import_rows(rows)

    @app.get("/api/inspection/templates")
    async def inspection_templates(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        from .app_platform import inspection_service

        service = inspection_service(runtime)
        return {"templates": [t.__dict__ for t in service.templates()]}

    @app.get("/api/knowledge/stale")
    async def knowledge_stale(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        if runtime.knowledge is None:
            return {"stale": []}
        return {"stale": [d.__dict__ for d in runtime.knowledge.stale()]}

    @app.get("/api/graph/query")
    async def graph_query(request: Request, source: str, relation: str = "") -> dict[str, Any]:
        _require_session(runtime, request)
        if runtime.graph is None:
            return {"edges": []}
        edges = runtime.graph.query(source, relation)
        return {"edges": [{"source": e.source, "relation": e.relation, "target": e.target} for e in edges]}

    @app.get("/api/ai-answers/{answer_id}")
    async def ai_answer(answer_id: str, request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        from .app_platform import get_answer

        answer = get_answer(runtime, answer_id)
        if answer is None:
            raise HTTPException(status_code=404, detail={"code": "ENVELOPE_INVALID", "message": "answer not found"})
        return answer.to_dict()

    app.include_router(create_harness_router(runtime, _require_session))

    # ---- auth ----
    @app.get("/login")
    async def login() -> RedirectResponse:
        if runtime.dev_provider is not None:
            # Dev tokens must not collapse every browser into the same `sub`;
            # otherwise a second session can approve another session's gates.
            issued = runtime.dev_provider.issue(
                scopes=settings.oauth_scopes,
                subject=f"dev-{secrets.token_hex(8)}",
            )
            claims = issued["payload"]
            session = runtime.sessions.create(
                access_token=issued["access_token"],
                scopes=tuple(issued["scope"].split()),
                subject=str(claims["sub"]),
                expires_at=float(claims["exp"]),
                jti=issued["jti"],
            )
            runtime.audit.record(
                layer="auth", action="token_issue", decision="allow",
                subject=redact(issued["access_token"], "token"), reason_code="OK",
                detail={"mode": "dev", "scopes": list(settings.oauth_scopes)},
            )
            response = RedirectResponse(settings.web_origin, status_code=303)
            response.set_cookie(COOKIE_NAME, session.session_id, httponly=True, samesite="lax", path="/")
            return response

        pair = new_pkce_pair()
        state = generate_state()
        nonce = generate_nonce()
        runtime.pending.add(
            PendingAuth(state=state, verifier=pair.verifier, scopes=settings.oauth_scopes, nonce=nonce)
        )
        client = OAuthClient(settings)
        url = client.build_authorize_url(
            state=state, code_challenge=pair.challenge, scopes=settings.oauth_scopes, nonce=nonce
        )
        return RedirectResponse(url, status_code=302)

    @app.get("/callback")
    async def callback(
        request: Request, code: str | None = None, state: str | None = None, error: str | None = None
    ) -> RedirectResponse:
        if error:
            raise HTTPException(status_code=400, detail={"code": AUTH_REJECTED, "message": error})
        pending = runtime.pending.pop(state)
        if pending is None or not verify_state(pending.state, state):
            raise HTTPException(
                status_code=400, detail={"code": STATE_MISMATCH, "message": "Authorization state validation failed"}
            )
        if not code:
            raise HTTPException(status_code=400, detail={"code": NO_CODE, "message": "Missing authorization code"})

        client = OAuthClient(settings)
        token: TokenSet = await client.exchange_code(code=code, code_verifier=pending.verifier)
        claims = await runtime.verifier.verify(token.access_token, None)
        try:
            id_claims = await runtime.verifier.verify_id_token(token.id_token, pending.nonce)
        except LoopError as exc:
            raise HTTPException(status_code=exc.http_status, detail=exc.to_payload()) from exc
        if id_claims.get("sub") != claims.subject:
            raise HTTPException(
                status_code=401,
                detail={"code": NONCE_MISMATCH, "message": "ID token subject does not match the access token"},
            )
        session = runtime.sessions.create(
            access_token=token.access_token,
            scopes=claims.scopes,
            subject=claims.subject,
            expires_at=token.expires_at or (time.time() + token.expires_in),
            refresh_token=token.refresh_token,
            jti=claims.raw.get("jti"),
        )
        runtime.audit.record(
            layer="auth", action="token_verify", decision="allow",
            subject=redact(token.access_token, "token"), reason_code="OK",
            detail={"subject": claims.subject, "scopes": list(claims.scopes)},
        )
        response = RedirectResponse(settings.web_origin, status_code=303)
        response.set_cookie(COOKIE_NAME, session.session_id, httponly=True, samesite="lax", path="/")
        return response

    @app.post("/api/revoke")
    async def revoke(request: Request) -> dict[str, Any]:
        session = _require_session(runtime, request)
        session.revoked = True
        runtime.verifier.revoke(session.jti)
        if runtime.dev_provider is None:
            client = OAuthClient(settings)
            try:
                await client.revoke(token=session.access_token)
            except LoopError:
                pass
        runtime.audit.record(
            layer="auth", action="token_revoke", decision="deny",
            subject=redact(session.access_token, "token"), reason_code="TOKEN_REVOKED",
            detail={"jti": session.jti},
        )
        return {"revoked": True, "jti": redact(session.jti, "jti")}

    @app.post("/api/peers/remove")
    async def remove_peer(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        # tailcat rebuild may block for the serve timeout; keep the API event loop free.
        try:
            remaining = await asyncio.to_thread(runtime.remove_peer, settings.agent_peer_key)
        except (LoopError, OSError) as exc:
            # A failed policy change is still a security-relevant attempt: leave a
            # deny audit and return the repository's structured error contract.
            # Raw OS errors come from tailcat rebuilds when the binary disappears
            # or becomes unexecutable; they are not allowed to leak as bare 500s.
            failure = (
                exc
                if isinstance(exc, LoopError)
                else LoopError(TAILCAT_MISSING, "tailcat policy rebuild failed (OS error)", 503)
            )
            runtime.audit.record(
                layer="network", action="allowlist_update", decision="deny",
                subject=redact(settings.agent_peer_key, "peer"), reason_code=failure.code,
            )
            raise HTTPException(
                status_code=failure.http_status, detail=failure.to_payload()
            ) from exc
        rebuilt = runtime.tunnel.health()
        runtime.audit.record(
            layer="network", action="allowlist_update", decision="deny",
            subject=redact(settings.agent_peer_key, "peer"), reason_code="PEER_NOT_ALLOWED",
            detail={"remaining": len(remaining), "rebuilt": rebuilt},
        )
        return {
            "removed": redact(settings.agent_peer_key, "peer"),
            "remaining": len(remaining),
            "rebuilt": rebuilt,
        }

    @app.post("/api/logout")
    async def logout(request: Request) -> dict[str, Any]:
        session = _session_of(runtime, request)
        runtime.sessions.drop(session.session_id if session else None)
        return {"ok": True}

    # ---- MCP catalog proxy (server-side guard; browser never supplies peer proof) ----
    @app.post("/api/mcp/call")
    async def mcp_call(request: Request) -> dict[str, Any]:
        session = _require_session(runtime, request)
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail={"code": MCP_METHOD_INVALID}) from exc
        body = body if isinstance(body, dict) else {}
        method = str(body.get("method", ""))
        params = body.get("params") or {}
        if not isinstance(params, dict):
            raise HTTPException(status_code=400, detail={"code": MCP_METHOD_INVALID})

        uri = str(params.get("uri", "a2ui://loop/read-metrics"))
        tool_name = str(params.get("name", ""))
        if method == "tools/list":
            scope = "mcp:read"
        elif method == "resources/read":
            tool_name = RESOURCE_TOOL.get(uri, "")
            scope = TOOLS[tool_name]["scope"] if tool_name in TOOLS else ""
        elif method == "tools/call":
            scope = TOOLS[tool_name]["scope"] if tool_name in TOOLS else ""
        else:
            scope = ""

        if not scope:
            raise HTTPException(status_code=400, detail={"code": MCP_METHOD_INVALID})

        decision = await runtime.guard.verify_request(
            runtime.settings.agent_peer_key, session.access_token, scope
        )
        if not decision.allowed:
            return {
                "content": [{"type": "text", "text": f"DENIED {decision.reason_code}"}],
                "isError": True,
            }

        if method == "tools/list":
            tools = []
            for descriptor in TOOLS.values():
                item = public_tool(descriptor)
                if item["name"] == "loop.read_metrics":
                    item["_meta"] = {"ui": {"resourceUri": uri}}
                tools.append(item)
            return {"tools": tools}

        if method == "resources/read":
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/a2ui+json",
                        "text": json.dumps(
                            mcp_tool_surface(tool_name, "MCP UI resource via A2UI catalog"),
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                    }
                ]
            }

        payload = mcp_execute(tool_name, params.get("arguments") or {})
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                }
            ],
            "structuredContent": payload,
        }

    @app.post("/api/gates/{task_id}/decision")
    async def gate_decision(task_id: str, request: Request) -> dict[str, Any]:
        session = _require_session(runtime, request)
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": GATE_REQUIRED, "message": "invalid gate decision"},
            ) from exc
        gate = body.get("gate") if isinstance(body, dict) else None
        approved = body.get("approved") if isinstance(body, dict) else None
        if not isinstance(gate, str) or not gate or not isinstance(approved, bool):
            raise HTTPException(
                status_code=400,
                detail={"code": GATE_REQUIRED, "message": "gate and approved are required"},
            )
        accepted = runtime.gates.decide(task_id, gate, session.subject, approved)
        if not accepted:
            runtime.audit.record(
                layer="gate",
                action=f"decision-rejected:{gate}",
                decision="deny",
                subject=redact(session.subject, "subject"),
                reason_code=GATE_REQUIRED,
                detail={"task_id": fingerprint(task_id), "gate": gate},
            )
            raise HTTPException(
                status_code=409,
                detail={"code": GATE_REQUIRED, "message": "no pending gate for this subject"},
            )
        return {"ok": True}

    # ---- AG-UI 1.0 runtime ----
    app.include_router(create_agui_router(app.state.agui))

    # ---- static front-end (optional) ----
    dist = Path(__file__).resolve().parents[2] / "web" / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="web")
    else:
        @app.get("/", response_class=HTMLResponse)
        async def placeholder() -> str:
            return (
                "<html><body style='background:#0B1020;color:#F1F5F9;font-family:sans-serif;padding:40px'>"
                "<h1>Loop PoC</h1><p>Front-end assets are not built.</p>"
                "<p>Dev mode: visit <code>http://127.0.0.1:5173</code>; or run <code>make build</code> and restart.</p>"
                "</body></html>"
            )

    return app


def create_mcp_app(runtime: Runtime) -> FastAPI:
    settings = runtime.settings
    app = FastAPI(title="Loop MCP Resource", version="0.1.0")
    app.include_router(
        create_router(runtime.guard, audit=runtime.audit, tunnel_token=runtime.tunnel_token)
    )

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {"ok": True, "allowed_peers": len(runtime.guard.allowed_peers), "port": settings.mcp_port}

    return app


class _QuietServer(uvicorn.Server):
    def install_signal_handlers(self) -> None:  # pragma: no cover - runs inside a thread
        return


def main() -> None:
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    runtime = Runtime.build(settings)

    # MCP resource service runs in a background thread
    mcp_app = create_mcp_app(runtime)
    mcp_config = uvicorn.Config(
        mcp_app, host=settings.host, port=settings.mcp_port, log_level="warning"
    )
    threading.Thread(target=_QuietServer(mcp_config).run, daemon=True).start()

    for _ in range(100):
        if _port_open(settings.mcp_port):
            break
        time.sleep(0.05)

    runtime.start_tunnel()
    log.info("MCP resource service: http://%s:%s/mcp", settings.host, settings.mcp_port)
    log.info("Tunnel local endpoint: %s (mode %s)", runtime.tunnel.local_endpoint, runtime.tunnel.mode)
    log.info("Console: http://%s:%s", settings.host, settings.api_port)

    api_app = create_api_app(runtime)
    try:
        uvicorn.run(
            api_app,
            host=settings.host,
            port=settings.api_port,
            log_level=settings.log_level.lower(),
        )
    finally:
        runtime.stop_tunnel()


def _port_open(port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":  # pragma: no cover
    main()
