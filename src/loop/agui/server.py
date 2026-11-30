"""FastAPI binding for the AG-UI 1.0 HTTP/SSE transport."""

from __future__ import annotations

from typing import Any

from ag_ui.core import RunAgentInput
from ag_ui.encoder import EventEncoder
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from ..audit import redact
from ..errors import SESSION_MISSING, safe_exception_detail
from ..session import SessionState
from .runtime import AguiRuntime

COOKIE_NAME = "loop_session"


def create_router(agui: AguiRuntime) -> APIRouter:
    router = APIRouter()

    @router.post("/api/agui/run")
    async def run(request: Request) -> StreamingResponse:
        session_id = request.cookies.get(COOKIE_NAME)
        session: SessionState | None = agui.runtime.sessions.get(session_id)
        if session is None or session.revoked or session.is_expired():
            raise HTTPException(
                status_code=401, detail={"code": SESSION_MISSING, "message": "Not authenticated"}
            )

        try:
            body: dict[str, Any] = await request.json()
            input = RunAgentInput.model_validate(body or {})
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "AGUI_INPUT_INVALID",
                    "message": safe_exception_detail(exc, "Invalid AG-UI run input"),
                },
            ) from exc

        agui.runtime.audit.record(
            layer="agui",
            action="run_start",
            decision="allow",
            subject=redact(session.access_token, "token"),
            reason_code="OK",
            detail={"thread_id": input.thread_id, "run_id": input.run_id},
        )
        encoder = EventEncoder()
        return StreamingResponse(
            agui.stream(input, session),
            media_type=encoder.get_content_type(),
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    return router
