"""AG-UI 1.0 event adapter for loop.

Orchestration logic emits semantic loop events; this module maps them to the
official AG-UI event families. A2UI 1.0 messages and audit records are carried
as CUSTOM payloads, while run/step/tool/state/reasoning/text/subagent/activity
use first-class AG-UI events.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Awaitable, Callable

from ag_ui.core import (
    ActivitySnapshotEvent,
    CustomEvent,
    EventType,
    ReasoningEndEvent,
    ReasoningMessageContentEvent,
    ReasoningMessageEndEvent,
    ReasoningMessageStartEvent,
    ReasoningStartEvent,
    RunErrorEvent,
    RunFinishedEvent,
    RunFinishedSuccessOutcome,
    RunStartedEvent,
    StateDeltaEvent,
    StepFinishedEvent,
    StepStartedEvent,
    SubagentErrorEvent,
    SubagentFinishedEvent,
    SubagentFinishedSuccessOutcome,
    SubagentStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from ag_ui.core import RunAgentInput

Emit = Callable[[Any], Awaitable[None]]

A2UI_EVENT = "loop:a2ui"
AUDIT_EVENT = "loop:audit"
DONE_EVENT = "loop:done"


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class AguiEventAdapter:
    """Maps loop orchestration events to AG-UI 1.0 wire events."""

    def __init__(self, *, thread_id: str, run_id: str, emit: Emit) -> None:
        self.thread_id = thread_id
        self.run_id = run_id
        self._emit = emit
        self._message_id = _id("msg")
        self._reasoning_id = _id("reason")
        self._text_open = False
        self._reasoning_open = False
        # AG-UI tracks active subagents by `subagent_run_id`. STARTED, FINISHED and
        # ERROR must all carry the same id, otherwise the official client rejects
        # the stream when it closes an unknown invocation.
        self._subagent_run_ids: dict[str, str] = {}
        self.message_count = 0

    async def started(self, input: RunAgentInput) -> None:
        await self._emit(
            RunStartedEvent(
                type=EventType.RUN_STARTED,
                thread_id=self.thread_id,
                run_id=self.run_id,
                input=input,
            )
        )

    async def step_started(self, name: str) -> None:
        await self._emit(StepStartedEvent(type=EventType.STEP_STARTED, step_name=name))

    async def step_finished(self, name: str) -> None:
        await self._emit(StepFinishedEvent(type=EventType.STEP_FINISHED, step_name=name))

    async def subagent_started(self, name: str, description: str = "") -> None:
        subagent_run_id = _id("subagent")
        self._subagent_run_ids[name] = subagent_run_id
        await self._emit(
            SubagentStartedEvent(
                type=EventType.SUBAGENT_STARTED,
                subagent_run_id=subagent_run_id,
                name=name,
                description=description,
            )
        )

    async def subagent_finished(self, name: str) -> None:
        subagent_run_id = self._subagent_run_ids.pop(name, None)
        if subagent_run_id is None:
            return
        await self._emit(
            SubagentFinishedEvent(
                type=EventType.SUBAGENT_FINISHED,
                subagent_run_id=subagent_run_id,
                result={"name": name, "ok": True},
                outcome=SubagentFinishedSuccessOutcome(),
            )
        )

    async def subagent_error(self, name: str, message: str, code: str = "SUBAGENT_FAILED") -> None:
        subagent_run_id = self._subagent_run_ids.pop(name, None)
        if subagent_run_id is None:
            return
        await self._emit(
            SubagentErrorEvent(
                type=EventType.SUBAGENT_ERROR,
                subagent_run_id=subagent_run_id,
                message=message,
                code=code,
            )
        )

    async def reasoning(self, text: str) -> None:
        if not self._reasoning_open:
            await self._emit(
                ReasoningStartEvent(
                    type=EventType.REASONING_START, message_id=self._reasoning_id
                )
            )
            await self._emit(
                ReasoningMessageStartEvent(
                    type=EventType.REASONING_MESSAGE_START,
                    message_id=self._reasoning_id,
                    role="reasoning",
                )
            )
            self._reasoning_open = True
        await self._emit(
            ReasoningMessageContentEvent(
                type=EventType.REASONING_MESSAGE_CONTENT,
                message_id=self._reasoning_id,
                delta=text,
            )
        )

    async def reasoning_end(self) -> None:
        if not self._reasoning_open:
            return
        await self._emit(
            ReasoningMessageEndEvent(
                type=EventType.REASONING_MESSAGE_END, message_id=self._reasoning_id
            )
        )
        await self._emit(
            ReasoningEndEvent(type=EventType.REASONING_END, message_id=self._reasoning_id)
        )
        self._reasoning_open = False

    async def text(self, text: str) -> None:
        if not self._text_open:
            await self._emit(
                TextMessageStartEvent(
                    type=EventType.TEXT_MESSAGE_START,
                    message_id=self._message_id,
                    role="assistant",
                )
            )
            self._text_open = True
        await self._emit(
            TextMessageContentEvent(
                type=EventType.TEXT_MESSAGE_CONTENT, message_id=self._message_id, delta=text
            )
        )

    async def text_end(self) -> None:
        if not self._text_open:
            return
        await self._emit(
            TextMessageEndEvent(type=EventType.TEXT_MESSAGE_END, message_id=self._message_id)
        )
        self._text_open = False

    async def tool_call(
        self, *, name: str, arguments: dict[str, Any], result: dict[str, Any], ok: bool
    ) -> None:
        call_id = _id("tool")
        await self._emit(
            ToolCallStartEvent(
                type=EventType.TOOL_CALL_START,
                tool_call_id=call_id,
                tool_call_name=name,
                parent_message_id=self._message_id,
            )
        )
        await self._emit(
            ToolCallArgsEvent(
                type=EventType.TOOL_CALL_ARGS,
                tool_call_id=call_id,
                delta=json.dumps(arguments, ensure_ascii=False, separators=(",", ":")),
            )
        )
        await self._emit(ToolCallEndEvent(type=EventType.TOOL_CALL_END, tool_call_id=call_id))
        await self._emit(
            ToolCallResultEvent(
                type=EventType.TOOL_CALL_RESULT,
                message_id=self._message_id,
                tool_call_id=call_id,
                content=json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                role="tool",
            )
        )
        await self.state(
            {
                "tool": {
                    "name": name,
                    "ok": ok,
                    "reason_code": result.get("reason_code", "OK"),
                }
            }
        )

    async def activity(self, message_id: str, activity_type: str, content: dict[str, Any]) -> None:
        await self._emit(
            ActivitySnapshotEvent(
                type=EventType.ACTIVITY_SNAPSHOT,
                message_id=message_id,
                activity_type=activity_type,
                content=content,
                replace=True,
            )
        )

    async def state(self, patch: dict[str, Any]) -> None:
        if not patch:
            return
        delta = [{"op": "add", "path": f"/{path}", "value": value} for path, value in patch.items()]
        await self._emit(StateDeltaEvent(type=EventType.STATE_DELTA, delta=delta))

    async def a2ui(self, messages: list[dict[str, Any]]) -> None:
        self.message_count += len(messages)
        await self._emit(CustomEvent(type=EventType.CUSTOM, name=A2UI_EVENT, value={"messages": messages}))

    async def audit(self, records: list[dict[str, Any]]) -> None:
        if not records:
            return
        await self._emit(CustomEvent(type=EventType.CUSTOM, name=AUDIT_EVENT, value={"records": records}))

    async def done(self, *, ok: bool, reason_code: str = "OK") -> None:
        await self.text_end()
        await self.reasoning_end()
        await self._emit(
            CustomEvent(
                type=EventType.CUSTOM,
                name=DONE_EVENT,
                value={
                    "ok": ok,
                    "reason_code": reason_code,
                    "messages": self.message_count,
                },
            )
        )
        await self._emit(
            RunFinishedEvent(
                type=EventType.RUN_FINISHED,
                thread_id=self.thread_id,
                run_id=self.run_id,
                outcome=RunFinishedSuccessOutcome(),
            )
        )

    async def error(self, code: str, message: str) -> None:
        await self.text_end()
        await self.reasoning_end()
        await self._emit(
            RunErrorEvent(type=EventType.RUN_ERROR, code=code, message=message)
        )

    # ---- Platform helpers: reuse official event族, no new SSE types ----
    async def envelope(self, answer: Any) -> None:
        """Emit a four-element answer via a CUSTOM event (reuses official EventType.CUSTOM)."""
        payload = answer.to_dict() if hasattr(answer, "to_dict") else dict(answer)
        await self._emit(
            CustomEvent(type=EventType.CUSTOM, name="loop:envelope", value=payload)
        )

    async def gate(
        self,
        gate: str,
        *,
        passed: bool,
        reason_code: str = "OK",
        task_id: str = "",
    ) -> None:
        """Emit a human-gate decision via CUSTOM + STATE_DELTA (no new SSE type)."""
        value: dict[str, Any] = {
            "gate": gate,
            "passed": passed,
            "reason_code": reason_code,
            "task_id": task_id,
        }
        await self._emit(CustomEvent(type=EventType.CUSTOM, name="loop:gate", value=value))
        await self.state({"gate": {"name": gate, "passed": passed, "reason_code": reason_code, "task_id": task_id}})
