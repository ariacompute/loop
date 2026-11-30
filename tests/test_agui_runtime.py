"""AG-UI 1.0 event adapter and runtime stream."""

from __future__ import annotations

import asyncio
import json

from ag_ui.core import AssistantMessage, RunAgentInput, UserMessage

from loop.agui.events import A2UI_EVENT, AUDIT_EVENT, DONE_EVENT, AguiEventAdapter
from loop.agui.runtime import AguiRuntime, _input_intent, _text_from_content
from loop.contracts.storage import current_subject
from loop.errors import LoopError
from loop.session import SessionState


def _type(event: object) -> str:
    value = getattr(event, "type", "")
    return str(getattr(value, "value", value))


def _events_from_sse(blob: str) -> list[dict[str, object]]:
    return [json.loads(line[6:]) for line in blob.splitlines() if line.startswith("data: ")]


async def test_adapter_emits_full_event_families() -> None:
    events: list[object] = []

    async def emit(event: object) -> None:
        events.append(event)

    adapter = AguiEventAdapter(thread_id="t", run_id="r", emit=emit)
    await adapter.started(RunAgentInput(thread_id="t", run_id="r", messages=[]))
    await adapter.step_started("delegate")
    await adapter.subagent_started("specialist")
    await adapter.subagent_started("failed-specialist")
    await adapter.reasoning("selected skill")
    await adapter.text("completed")
    await adapter.tool_call(name="loop.read_metrics", arguments={}, result={}, ok=True)
    await adapter.activity("m1", "loop.twoGate", {"decision": "allow"})
    await adapter.state({"guard": {"decision": "allow"}})
    await adapter.a2ui([{"version": "1.0", "deleteSurface": {"surfaceId": "x"}}])
    await adapter.audit([{"seq": 1}])
    await adapter.subagent_finished("specialist")
    await adapter.subagent_error("failed-specialist", "denied", "CAPABILITY_DENIED")
    await adapter.step_finished("delegate")
    await adapter.done(ok=True)

    started = next(
        event
        for event in events
        if _type(event) == "SUBAGENT_STARTED" and getattr(event, "name", "") == "specialist"
    )
    finished = next(event for event in events if _type(event) == "SUBAGENT_FINISHED")
    assert finished.subagent_run_id == started.subagent_run_id

    failed_started = next(
        event
        for event in events
        if _type(event) == "SUBAGENT_STARTED"
        and getattr(event, "name", "") == "failed-specialist"
    )
    subagent_error = next(event for event in events if _type(event) == "SUBAGENT_ERROR")
    assert subagent_error.subagent_run_id == failed_started.subagent_run_id
    assert subagent_error.code == "CAPABILITY_DENIED"

    before = len(events)
    await adapter.subagent_finished("unknown")
    await adapter.subagent_error("unknown", "ignored")
    assert len(events) == before

    types = [_type(event) for event in events]
    assert "RUN_STARTED" in types
    assert "STEP_STARTED" in types
    assert "SUBAGENT_STARTED" in types
    assert "REASONING_MESSAGE_CONTENT" in types
    assert "TEXT_MESSAGE_CONTENT" in types
    assert "TOOL_CALL_RESULT" in types
    assert "ACTIVITY_SNAPSHOT" in types
    assert "STATE_DELTA" in types
    assert "RUN_FINISHED" in types
    assert [getattr(event, "name", "") for event in events] and any(
        getattr(event, "name", "") in {A2UI_EVENT, AUDIT_EVENT, DONE_EVENT}
        for event in events
    )


async def test_adapter_reuses_open_message_streams() -> None:
    events: list[object] = []

    async def emit(event: object) -> None:
        events.append(event)

    adapter = AguiEventAdapter(thread_id="t", run_id="r", emit=emit)
    await adapter.reasoning("first")
    await adapter.reasoning("second")
    await adapter.text("a")
    await adapter.text("b")

    types = [_type(event) for event in events]
    assert types.count("REASONING_START") == 1
    assert types.count("REASONING_MESSAGE_START") == 1
    assert types.count("TEXT_MESSAGE_START") == 1
    assert types.count("REASONING_MESSAGE_CONTENT") == 2
    assert types.count("TEXT_MESSAGE_CONTENT") == 2


def test_intent_from_forwarded_props() -> None:
    input = RunAgentInput(
        thread_id="t",
        run_id="r",
        messages=[],
        forwarded_props={"action": "loop:refresh", "value": "collect again"},
    )
    assert _input_intent(input) == "collect again"

    placeholder = RunAgentInput(
        thread_id="t",
        run_id="r",
        messages=[],
        forwarded_props={"action": "loop:refresh", "value": "UI action"},
    )
    assert _input_intent(placeholder) == "Re-collect one resource metric"
    placeholder_intent = RunAgentInput(
        thread_id="t",
        run_id="r",
        messages=[],
        forwarded_props={"intent": "UI action", "action": "loop:refresh"},
    )
    assert _input_intent(placeholder_intent) == "Re-collect one resource metric"


async def test_gate_task_id_is_server_generated(runtime, monkeypatch) -> None:
    seen: dict[str, str] = {}

    async def fake_handle(*, intent, token, peer_key, events, task_id, subject, **kwargs):
        seen["task_id"] = task_id
        return {"ok": True, "reason_code": "OK"}

    monkeypatch.setattr(runtime.orchestrator, "handle", fake_handle)
    agui = AguiRuntime(runtime)
    input = RunAgentInput(thread_id="t", run_id="client-run", messages=[])
    session = SessionState(session_id="s", access_token="token")
    [chunk async for chunk in agui.stream(input, session)]
    assert seen["task_id"] and seen["task_id"] != "client-run"


async def test_runtime_streams_agui_sse(runtime, monkeypatch) -> None:
    async def fake_handle(*, intent, token, peer_key, events, **kwargs):
        runtime.audit.record(
            layer="a2a",
            action="stub",
            decision="allow",
            subject="peer:sha256:stub",
            reason_code="OK",
            detail={},
        )
        await events.step_started("stub")
        await events.a2ui([{"version": "1.0", "deleteSurface": {"surfaceId": "x"}}])
        return {"ok": True, "reason_code": "OK"}

    monkeypatch.setattr(runtime.orchestrator, "handle", fake_handle)
    agui = AguiRuntime(runtime)
    input = RunAgentInput(
        thread_id="t", run_id="r", messages=[], forwarded_props={"intent": "Collect metrics"}
    )
    session = SessionState(session_id="s", access_token="token")
    chunks = [chunk async for chunk in agui.stream(input, session)]
    blob = "".join(chunks)
    assert "RUN_STARTED" in blob
    assert "STEP_STARTED" in blob
    assert A2UI_EVENT in blob
    assert "RUN_FINISHED" in blob

    events = _events_from_sse(blob)
    names = [event.get("name") for event in events]
    assert names.index(AUDIT_EVENT) < names.index(DONE_EVENT)
    assert events[-1]["type"] == "RUN_FINISHED"

    async def failing_handle(*, intent, token, peer_key, events, **kwargs):
        runtime.audit.record(
            layer="a2a",
            action="stub",
            decision="deny",
            subject="peer:sha256:stub",
            reason_code="SCOPE_DENIED",
            detail={},
        )
        raise LoopError("SCOPE_DENIED", "denied")

    monkeypatch.setattr(runtime.orchestrator, "handle", failing_handle)
    chunks = [chunk async for chunk in agui.stream(input, session)]
    error_events = _events_from_sse("".join(chunks))
    assert AUDIT_EVENT in [event.get("name") for event in error_events[:-1]]
    assert error_events[-1]["type"] == "RUN_ERROR"

    async def crashing_handle(*, intent, token, peer_key, events, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(runtime.orchestrator, "handle", crashing_handle)
    chunks = [chunk async for chunk in agui.stream(input, session)]
    blob = "".join(chunks)
    assert "RuntimeError" not in blob
    assert "Internal error" in blob


async def test_adapter_noop_state_and_reasoning_end() -> None:
    events: list[object] = []

    async def emit(event: object) -> None:
        events.append(event)

    adapter = AguiEventAdapter(thread_id="t", run_id="r", emit=emit)
    await adapter.reasoning_end()
    await adapter.state({})
    assert events == []


def test_text_from_content_variants() -> None:
    assert _text_from_content("plain") == "plain"
    assert _text_from_content(["a", {"text": "b"}, {"other": "c"}, 7]) == "a b"
    assert _text_from_content({"not": "text"}) == ""


def test_intent_from_action_mapping_and_messages() -> None:
    refresh = RunAgentInput(
        thread_id="t", run_id="r", messages=[], forwarded_props={"action": "loop:refresh"}
    )
    assert _input_intent(refresh) == "Re-collect one resource metric"

    unknown = RunAgentInput(
        thread_id="t", run_id="r", messages=[], forwarded_props={"action": "loop:unknown"}
    )
    assert _input_intent(unknown) == "loop:unknown"

    user = UserMessage(id="m1", role="user", content="from message")
    from_message = RunAgentInput(thread_id="t", run_id="r", messages=[user])
    assert _input_intent(from_message) == "from message"

    fallback = RunAgentInput(thread_id="t", run_id="r", messages=[])
    assert _input_intent(fallback) == "Collect one resource metric"


def test_intent_ignores_unusable_forwarded_props_and_messages() -> None:
    input = RunAgentInput(
        thread_id="t",
        run_id="r",
        forwarded_props=["not a mapping"],
        messages=[
            AssistantMessage(id="a1", role="assistant", content="assistant text"),
            UserMessage(id="u1", role="user", content="   "),
        ],
    )
    assert _input_intent(input) == "Collect one resource metric"


async def test_runtime_cancels_worker_on_stream_close(runtime, monkeypatch) -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def hanging_handle(*, intent, token, peer_key, events, **kwargs):
        started.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(runtime.orchestrator, "handle", hanging_handle)
    agui = AguiRuntime(runtime)
    input = RunAgentInput(
        thread_id="t", run_id="r", messages=[], forwarded_props={"intent": "Collect metrics"}
    )
    session = SessionState(session_id="s", access_token="token")
    stream = agui.stream(input, session)
    await anext(stream)
    await asyncio.wait_for(started.wait(), timeout=1)
    await stream.aclose()
    await asyncio.sleep(0)
    assert cancelled.is_set()


async def test_runtime_sets_request_subject_for_rls(runtime, monkeypatch) -> None:
    seen = {}

    async def fake_handle(*, intent, token, peer_key, events, **kwargs):
        seen["subject"] = current_subject.get()
        return {"ok": True, "reason_code": "OK"}

    monkeypatch.setattr(runtime.orchestrator, "handle", fake_handle)
    session = SessionState(session_id="s", access_token="token", subject="alice")
    agui = AguiRuntime(runtime)
    input = RunAgentInput(thread_id="t", run_id="r", messages=[], forwarded_props={"intent": "metrics"})
    [chunk async for chunk in agui.stream(input, session)]
    assert seen["subject"] == "alice"
    assert current_subject.get() == ""


async def test_runtime_streams_denied_path(runtime, monkeypatch) -> None:
    async def denied_handle(*, intent, token, peer_key, events, **kwargs):  # type: ignore[no-untyped-def]
        return {"ok": False, "reason_code": "SCOPE_DENIED"}

    monkeypatch.setattr(runtime.orchestrator, "handle", denied_handle)
    agui = AguiRuntime(runtime)
    input = RunAgentInput(
        thread_id="t", run_id="r", messages=[], forwarded_props={"intent": "Write a note"}
    )
    session = SessionState(session_id="s", access_token="token")
    chunks = [chunk async for chunk in agui.stream(input, session)]
    blob = "".join(chunks)
    assert "Request denied (SCOPE_DENIED)" in blob
    assert "RUN_FINISHED" in blob


async def test_runtime_stream_cancels_worker_on_early_close(runtime, monkeypatch) -> None:
    async def slow_handle(*, intent, token, peer_key, events):  # type: ignore[no-untyped-def]
        await asyncio.sleep(30)
        return {"ok": True}

    monkeypatch.setattr(runtime.orchestrator, "handle", slow_handle)
    agui = AguiRuntime(runtime)
    input = RunAgentInput(thread_id="t", run_id="r", messages=[])
    session = SessionState(session_id="s", access_token="token")
    stream = agui.stream(input, session)
    first = await anext(stream)
    assert "RUN_STARTED" in first
    await stream.aclose()
    await asyncio.sleep(0)
