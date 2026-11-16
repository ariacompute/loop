"""FastAPI composition: auth callback, SSE stream, event feedback, health and revocation, plus a standalone MCP service."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .a2a import orchestrator_card, specialist_card
from .a2ui import ENVELOPE_KEYS, describe
from .audit import redact
from .config import load_settings
from .errors import SESSION_MISSING, LoopError
from .mcp import create_router
from .oauth import OAuthClient, new_pkce_pair, TokenSet
from .oauth.pkce import generate_nonce, generate_state, verify_state
from .runtime import Runtime
from .session import PendingAuth, SessionState

COOKIE_NAME = "loop_session"
log = logging.getLogger("loop.app")


@dataclass
class StreamChannel:
    stream_id: str
    queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    done: bool = False
    created_at: float = field(default_factory=time.time)


def _sse(event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def _session_of(runtime: Runtime, request: Request) -> SessionState | None:
    return runtime.sessions.get(request.cookies.get(COOKIE_NAME))


def _require_session(runtime: Runtime, request: Request) -> SessionState:
    session = _session_of(runtime, request)
    if session is None:
        raise HTTPException(status_code=401, detail={"code": SESSION_MISSING, "message": "Not authenticated"})
    return session


def _register_stream(app: FastAPI) -> StreamChannel:
    import secrets

    channel = StreamChannel(stream_id=secrets.token_urlsafe(12))
    app.state.streams[channel.stream_id] = channel
    return channel


async def _run_round(
    runtime: Runtime, channel: StreamChannel, session: SessionState, intent: str
) -> None:
    async def emit(event: str, data: dict[str, Any]) -> None:
        await channel.queue.put((event, data))

    try:
        await runtime.orchestrator.handle(
            intent=intent,
            token=session.access_token,
            peer_key=runtime.settings.agent_peer_key,
            emit=emit,
        )
    except LoopError as exc:
        await emit("error", exc.to_payload())
    except Exception as exc:  # pragma: no cover - fallback
        log.exception("Orchestration round exception")
        await emit("error", {"code": "INTERNAL", "message": exc.__class__.__name__})
    finally:
        channel.done = True
        await channel.queue.put(("__end__", {}))


def create_api_app(runtime: Runtime) -> FastAPI:
    settings = runtime.settings
    app = FastAPI(title="Loop Security PoC", version="0.1.0")
    app.state.runtime = runtime
    app.state.streams = {}

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.web_origin, "http://127.0.0.1:5173", "http://localhost:5173"],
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
        return {
            "version": "v0.9",
            "operations": list(ENVELOPE_KEYS),
            "components": describe(),
        }

    @app.get("/api/audit")
    async def audit_tail(limit: int = 120) -> dict[str, Any]:
        records = runtime.audit.recent(max(1, min(limit, 300)))
        return {"events": [record.to_dict() for record in records]}

    @app.get("/api/cards")
    async def cards() -> dict[str, Any]:
        return {
            "orchestrator": runtime.orchestrator_card.to_dict(),
            "specialist": specialist_card().to_dict(),
            "peer_orchestrator": orchestrator_card().to_dict(),
        }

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

    # ---- orchestration and streaming ----
    @app.post("/api/intent")
    async def intent(request: Request) -> dict[str, Any]:
        session = _require_session(runtime, request)
        body = await request.json()
        text = str((body or {}).get("intent", "")).strip() or "Collect one resource metric"
        channel = _register_stream(app)
        asyncio.create_task(_run_round(runtime, channel, session, text))
        return {"stream_id": channel.stream_id, "stream_url": f"/api/stream/{channel.stream_id}"}

    @app.post("/api/events")
    async def events(request: Request) -> dict[str, Any]:
        session = _require_session(runtime, request)
        body = await request.json()
        body = body or {}
        # Accept the official A2UI action envelope as well as the legacy action/value form.
        action_payload = body.get("action")
        if isinstance(action_payload, dict):
            action = str(action_payload.get("name", "submit"))
            context = action_payload.get("context") or {}
            value = str(context.get("value", "")).strip()
        else:
            action = str(body.get("action", "submit"))
            context = body.get("context") or {}
            value = str(body.get("value", "")).strip()
        mapping = {"loop:refresh": "Re-collect one resource metric"}
        text = value or mapping.get(action, action)
        runtime.audit.record(
            layer="a2ui", action="event_received", decision="allow",
            subject=redact(session.access_token, "token"), reason_code="OK",
            detail={"action": action, "surface": body.get("surfaceId", "main"), "context_keys": sorted(context)},
        )
        channel = _register_stream(app)
        asyncio.create_task(_run_round(runtime, channel, session, text))
        return {"stream_id": channel.stream_id, "stream_url": f"/api/stream/{channel.stream_id}"}

    @app.get("/api/stream/{stream_id}")
    async def stream(stream_id: str) -> StreamingResponse:
        channel = app.state.streams.get(stream_id)
        if channel is None:
            raise HTTPException(status_code=404, detail={"code": "STREAM_NOT_FOUND"})

        async def generator():
            last_audit = 0
            last_tick = time.time()
            while True:
                event: str | None
                data: dict[str, Any]
                try:
                    event, data = await asyncio.wait_for(channel.queue.get(), timeout=0.4)
                except asyncio.TimeoutError:
                    event, data = None, {}
                if event == "__end__":
                    break
                if event:
                    yield _sse(event, data)
                for record in runtime.audit.since(last_audit):
                    last_audit = record.seq
                    yield _sse("audit", record.to_dict())
                if time.time() - last_tick > 20:
                    last_tick = time.time()
                    yield _sse("tick", {"ts": time.time()})
                if channel.done and channel.queue.empty():
                    break

        return StreamingResponse(
            generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
        )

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
