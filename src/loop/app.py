"""FastAPI composition: OAuth callback, AG-UI 1.0 run stream, health, revocation and MCP service."""

from __future__ import annotations

import json
import logging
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
from .mcp.server import _execute as mcp_execute
from .audit import redact
from .config import load_settings
from .errors import SESSION_MISSING, LoopError
from .harness.api import create_router as create_harness_router
from .mcp import create_router
from .oauth import OAuthClient, new_pkce_pair, TokenSet
from .oauth.pkce import generate_nonce, generate_state, verify_state
from .runtime import Runtime
from .session import PendingAuth, SessionState

COOKIE_NAME = "loop_session"
log = logging.getLogger("loop.app")


def _session_of(runtime: Runtime, request: Request) -> SessionState | None:
    return runtime.sessions.get(request.cookies.get(COOKIE_NAME))


def _require_session(runtime: Runtime, request: Request) -> SessionState:
    session = _session_of(runtime, request)
    if session is None:
        raise HTTPException(status_code=401, detail={"code": SESSION_MISSING, "message": "Not authenticated"})
    return session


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

    # ---- health and status ----
    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        layers = runtime.layer_health()
        ok = all(bool(layer.get("ok")) for layer in layers.values())  # type: ignore[union-attr]
        return {"ok": ok, "uptime_s": round(time.time() - runtime.started_at, 1), "layers": layers}

    @app.get("/api/status")
    async def status(request: Request) -> dict[str, Any]:
        session = _session_of(runtime, request)
        peers = runtime.guard.allowed_peers
        return {
            "auth": {
                "mode": settings.auth_mode,
                "authenticated": session is not None,
                "subject": session.subject if session else None,
                "scopes": list(session.scopes) if session else [],
                "token": redact(session.access_token, "token") if session else None,
                "expires_at": session.expires_at if session else None,
                "revoked": session.revoked if session else False,
                "required_scope": settings.required_scope,
            },
            "network": {
                **runtime.tunnel.status(),
                "peer": redact(settings.agent_peer_key, "peer"),
                "allowed_peers": len(peers),
                "allowed_peer_subjects": [redact(p, "peer") for p in peers],
            },
            "layers": runtime.layer_health(),
            "cards": {
                "orchestrator": runtime.orchestrator_card.to_dict(),
                "specialist": runtime.specialist_card.to_dict(),
            },
        }

    @app.get("/api/catalog")
    async def catalog() -> dict[str, Any]:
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
    async def audit_tail(limit: int = 120) -> dict[str, Any]:
        records = runtime.audit.recent(max(1, min(limit, 300)))
        return {"events": [record.to_dict() for record in records]}

    @app.get("/api/cards")
    async def cards() -> dict[str, Any]:
        merged = runtime.plugins.merge_card(runtime.orchestrator_card) if runtime.plugins else runtime.orchestrator_card
        return {
            "orchestrator": runtime.orchestrator_card.to_dict(),
            "specialist": specialist_card().to_dict(),
            "peer_orchestrator": orchestrator_card().to_dict(),
            "merged": merged.to_dict(),
        }

    # ---- platform: plugins / components / contracts ----
    @app.get("/api/plugins")
    async def plugins() -> dict[str, Any]:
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
    async def assets(kind: str = "") -> dict[str, Any]:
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
    async def inspection_templates() -> dict[str, Any]:
        from .app_platform import inspection_service

        service = inspection_service(runtime)
        return {"templates": [t.__dict__ for t in service.templates()]}

    @app.get("/api/knowledge/stale")
    async def knowledge_stale() -> dict[str, Any]:
        if runtime.knowledge is None:
            return {"stale": []}
        return {"stale": [d.__dict__ for d in runtime.knowledge.stale()]}

    @app.get("/api/graph/query")
    async def graph_query(source: str, relation: str = "") -> dict[str, Any]:
        if runtime.graph is None:
            return {"edges": []}
        edges = runtime.graph.query(source, relation)
        return {"edges": [{"source": e.source, "relation": e.relation, "target": e.target} for e in edges]}

    @app.get("/api/ai-answers/{answer_id}")
    async def ai_answer(answer_id: str) -> dict[str, Any]:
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
            issued = runtime.dev_provider.issue(scopes=settings.oauth_scopes)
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
            raise HTTPException(status_code=400, detail={"code": "AUTH_REJECTED", "message": error})
        pending = runtime.pending.pop(state)
        if pending is None or not verify_state(pending.state, state):
            raise HTTPException(
                status_code=400, detail={"code": "STATE_MISMATCH", "message": "Authorization state validation failed"}
            )
        if not code:
            raise HTTPException(status_code=400, detail={"code": "NO_CODE", "message": "Missing authorization code"})

        client = OAuthClient(settings)
        token: TokenSet = await client.exchange_code(code=code, code_verifier=pending.verifier)
        claims = await runtime.verifier.verify(token.access_token, None)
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
        return {"revoked": True, "jti": session.jti}

    @app.post("/api/peers/remove")
    async def remove_peer(request: Request) -> dict[str, Any]:
        _require_session(runtime, request)
        remaining = runtime.remove_peer(settings.agent_peer_key)
        runtime.audit.record(
            layer="network", action="allowlist_update", decision="deny",
            subject=redact(settings.agent_peer_key, "peer"), reason_code="PEER_NOT_ALLOWED",
            detail={"remaining": len(remaining)},
        )
        return {"removed": redact(settings.agent_peer_key, "peer"), "remaining": len(remaining)}

    @app.post("/api/logout")
    async def logout(request: Request) -> dict[str, Any]:
        session = _session_of(runtime, request)
        runtime.sessions.drop(session.session_id if session else None)
        return {"ok": True}

    # ---- MCP catalog proxy (server-side guard; browser never supplies peer proof) ----
    @app.post("/api/mcp/call")
    async def mcp_call(request: Request) -> dict[str, Any]:
        session = _require_session(runtime, request)
        body = await request.json()
        body = body or {}
        method = str(body.get("method", ""))
        params = body.get("params") or {}

        if method == "tools/list":
            return {
                "tools": [
                    {
                        "name": "loop.read_metrics",
                        "description": "Return redacted resource metrics and an A2UI 1.0 payload.",
                        "_meta": {"ui": {"resourceUri": "a2ui://loop/read-metrics"}},
                    },
                    {
                        "name": "loop.write_note",
                        "description": "Write a note (requires mcp:write).",
                    },
                ]
            }
        if method == "resources/read":
            uri = str(params.get("uri", "a2ui://loop/read-metrics"))
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/a2ui+json",
                        "text": json.dumps(
                            mcp_tool_surface("loop.read_metrics", "MCP UI resource via A2UI catalog"),
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                    }
                ]
            }
        if method != "tools/call":
            raise HTTPException(status_code=400, detail={"code": "MCP_METHOD_INVALID"})

        tool_name = str(params.get("name", ""))
        scope = "mcp:write" if tool_name == "loop.write_note" else "mcp:read"
        decision = await runtime.guard.verify_request(
            runtime.settings.agent_peer_key, session.access_token, scope
        )
        if not decision.allowed:
            return {
                "content": [{"type": "text", "text": f"DENIED {decision.reason_code}"}],
                "isError": True,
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
