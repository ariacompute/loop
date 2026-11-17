"""AG-UI 1.0 event adapter and runtime stream."""

from __future__ import annotations

from ag_ui.core import RunAgentInput

from loop.agui.events import A2UI_EVENT, AUDIT_EVENT, DONE_EVENT, AguiEventAdapter
from loop.agui.runtime import AguiRuntime, _input_intent
from loop.session import SessionState


def _type(event: object) -> str:
    value = getattr(event, "type", "")
    return str(getattr(value, "value", value))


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


def test_intent_from_forwarded_props() -> None:
    input = RunAgentInput(
        thread_id="t",
        run_id="r",
        messages=[],
        forwarded_props={"action": "loop:refresh", "value": "collect again"},
    )
    assert _input_intent(input) == "collect again"


async def test_runtime_streams_agui_sse(runtime, monkeypatch) -> None:
    async def fake_handle(*, intent, token, peer_key, events):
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
