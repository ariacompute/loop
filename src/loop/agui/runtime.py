"""AG-UI 1.0 runtime bridging HTTP runs to the loop orchestrator."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, AsyncIterator

from ag_ui.core import RunAgentInput
from ag_ui.encoder import EventEncoder

from ..contracts.storage import current_subject
from ..errors import INTERNAL, LoopError, safe_exception_detail
from ..runtime import Runtime
from ..session import SessionState
from .events import AguiEventAdapter


def _text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                text = part.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return " ".join(parts)
    return ""


def _input_intent(input: RunAgentInput) -> str:
    forwarded = input.forwarded_props or {}
    if isinstance(forwarded, dict):
        explicit = forwarded.get("intent")
        if (
            isinstance(explicit, str)
            and explicit.strip()
            and explicit.strip().lower() != "ui action"
        ):
            return explicit.strip()
        action = forwarded.get("action")
        if isinstance(action, str) and action.strip():
            mapping = {"loop:refresh": "Re-collect one resource metric"}
            value = forwarded.get("value")
            if (
                isinstance(value, str)
                and value.strip()
                and value.strip().lower() != "ui action"
            ):
                return value.strip()
            return mapping.get(action, action)
    for message in reversed(input.messages or []):
        payload = getattr(message, "content", None)
        if getattr(message, "role", None) == "user":
            text = _text_from_content(payload).strip()
            if text:
                return text
    return "Collect one resource metric"


class AguiRuntime:
    """Runs one AG-UI request and streams official AG-UI SSE events."""

    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime
        self.encoder = EventEncoder()

    async def stream(self, input: RunAgentInput, session: SessionState) -> AsyncIterator[str]:
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def emit(event: Any) -> None:
            await queue.put(self.encoder.encode(event))

        # AG-UI run_id stays client-owned for protocol compatibility; the gate
        # task_id is server-generated so a client cannot pre-claim a decision.
        run_id = input.run_id or uuid.uuid4().hex
        task_id = uuid.uuid4().hex
        adapter = AguiEventAdapter(
            thread_id=input.thread_id or uuid.uuid4().hex,
            run_id=run_id,
            emit=emit,
        )
        last_audit = 0
        recent = self.runtime.audit.recent(1)
        if recent:
            last_audit = recent[-1].seq

        async def emit_audit() -> None:
            await adapter.audit(
                [record.to_dict() for record in self.runtime.audit.since(last_audit)]
            )

        async def worker() -> None:
            ok = False
            reason_code = "OK"
            subject_token = current_subject.set(session.subject)
            try:
                await adapter.started(input)
                intent = _input_intent(input)
                await adapter.step_started("orchestrator")
                await adapter.reasoning(f"Selected intent: {intent[:80]}")
                result = await self.runtime.orchestrator.handle(
                    intent=intent,
                    token=session.access_token,
                    peer_key=self.runtime.settings.agent_peer_key,
                    events=adapter,
                    task_id=task_id,
                    subject=session.subject,
                    scopes=session.scopes,
                )
                ok = bool(result.get("ok"))
                reason_code = str(result.get("reason_code", "OK"))
                await adapter.step_finished("orchestrator")
                if ok:
                    await adapter.text("Request completed; A2UI 1.0 surfaces were streamed.")
                else:
                    await adapter.text(f"Request denied ({reason_code}).")
                await emit_audit()
                await adapter.done(ok=ok, reason_code=reason_code)
            except LoopError as exc:
                reason_code = exc.code
                await emit_audit()
                await adapter.error(exc.code, exc.message)
            except Exception as exc:  # pragma: no cover - defensive fallback
                reason_code = INTERNAL
                await emit_audit()
                await adapter.error("INTERNAL", safe_exception_detail(exc, "Internal error"))
            finally:
                current_subject.reset(subject_token)
                await queue.put(None)

        task = asyncio.create_task(worker())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield item
        finally:
            if not task.done():
                task.cancel()
