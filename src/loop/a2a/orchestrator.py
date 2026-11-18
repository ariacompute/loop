"""A2A Orchestrator: discover capability -> delegate -> aggregate -> A2UI 1.0.

Only skills explicitly declared on the specialist AgentCard may be delegated.
All events are emitted through the AG-UI 1.0 event adapter.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from ..agui.events import AguiEventAdapter
from ..a2ui import (
    create_message_processor,
    denied,
    extract_messages,
    four_element,
    result,
    thinking,
    validate_messages,
)
from ..audit import AuditLog, redact
from .cards import AgentCard, AgentSkill, choose_skill
from .specialist import SpecialistAgent, SpecialistResult

# Plugin dispatch hook: (skill, intent, token, events) -> result payload.
PluginDispatch = Callable[[AgentSkill, str, str, AguiEventAdapter], Awaitable[dict[str, Any]]]


@dataclass
class Orchestrator:
    card: AgentCard
    specialist: SpecialistAgent
    specialist_card: AgentCard
    audit: AuditLog
    skill_resolver: Callable[[str], AgentCard] | None = None
    plugin_dispatch: PluginDispatch | None = None
    envelopes: dict[str, Any] = field(default_factory=dict)

    async def _emit_ui(
        self, events: AguiEventAdapter, validator: Any, messages: list[dict[str, Any]]
    ) -> int:
        validated = validate_messages(messages, validator)
        await events.a2ui(validated)
        return len(validated)

    async def handle(
        self,
        *,
        intent: str,
        token: str,
        peer_key: str,
        events: AguiEventAdapter,
    ) -> dict[str, Any]:
        subject = redact(peer_key, "peer")
        safe_intent = (intent or "").strip()
        validator = create_message_processor()

        self.audit.record(
            layer="a2a",
            action="orchestrator_receive",
            decision="allow",
            subject=subject,
            reason_code="OK",
            detail={"agent": self.card.name, "intent": safe_intent[:80]},
        )
        await events.step_started("delegate")
        await events.subagent_started(self.specialist_card.name, "A2A skill delegation")
        sent = await self._emit_ui(events, validator, thinking(safe_intent))

        active_card = (
            self.skill_resolver(safe_intent) if self.skill_resolver else self.specialist_card
        )
        skill = choose_skill(active_card, safe_intent)
        if skill is None:
            self.audit.record(
                layer="a2a",
                action="delegate",
                decision="deny",
                subject=subject,
                reason_code="CAPABILITY_DENIED",
                detail={"target": self.specialist_card.name},
            )
            sent += await self._emit_ui(
                events,
                validator,
                denied("CAPABILITY_DENIED", "Specialist has not declared a skill for this intent"),
            )
            self.audit.record(
                layer="a2ui",
                action="render",
                decision="allow",
                subject=subject,
                reason_code="CAPABILITY_DENIED",
                detail={"messages": sent, "surface": "main", "version": "1.0"},
            )
            await events.subagent_error(
                self.specialist_card.name,
                "Specialist has not declared a skill for this intent",
                "CAPABILITY_DENIED",
            )
            await events.step_finished("delegate")
            return {"ok": False, "reason_code": "CAPABILITY_DENIED", "messages": sent}

        self.audit.record(
            layer="a2a",
            action="delegate",
            decision="allow",
            subject=subject,
            reason_code="OK",
            detail={
                "skill": skill.id,
                "target": self.specialist_card.name,
                "required_scope": skill.required_scope,
            },
        )
        await events.reasoning(f"Selected skill {skill.id} from the specialist AgentCard.")

        if skill.plugin_of and self.plugin_dispatch is not None:
            plugin_payload = await self.plugin_dispatch(skill, safe_intent, token, events)
            envelope = plugin_payload.get("envelope")
            if envelope is not None:
                self.envelopes[envelope.answer_id] = envelope
                await events.envelope(envelope)
                sent += await self._emit_ui(events, validator, four_element(envelope))
            safe_payload = {k: v for k, v in plugin_payload.items() if k != "envelope"}
            result_data = plugin_payload.get("result") or SpecialistResult(
                ok=True, tool=f"plugin:{skill.id}", payload=safe_payload
            )
        else:
            result_data = await self.specialist.run(skill, safe_intent, token)
        tool_arguments = {"note": safe_intent[:280]} if result_data.tool == "loop.write_note" else {}
        await events.tool_call(
            name=result_data.tool,
            arguments=tool_arguments,
            result={
                "ok": result_data.ok,
                "reason_code": result_data.reason_code,
                "payload": result_data.payload,
            },
            ok=result_data.ok,
        )

        if not result_data.ok:
            self.audit.record(
                layer="a2a",
                action="delegate_result",
                decision="deny",
                subject=subject,
                reason_code=result_data.reason_code,
                detail={"skill": skill.id, "tool": result_data.tool},
            )
            sent += await self._emit_ui(
                events,
                validator,
                denied(result_data.reason_code, result_data.message or "Resource access failed"),
            )
            self.audit.record(
                layer="a2ui",
                action="render",
                decision="allow",
                subject=subject,
                reason_code=result_data.reason_code,
                detail={"messages": sent, "surface": "main", "version": "1.0"},
            )
            await events.subagent_error(
                self.specialist_card.name,
                result_data.message or "Resource access failed",
                result_data.reason_code,
            )
            await events.step_finished("delegate")
            return {
                "ok": False,
                "reason_code": result_data.reason_code,
                "messages": sent,
            }

        mcp_ui_messages = extract_messages(result_data.payload)
        if mcp_ui_messages:
            sent += await self._emit_ui(events, validator,mcp_ui_messages)

        metrics = list(result_data.payload.get("metrics") or [])
        note = None
        if result_data.tool == "loop.write_note":
            note = f"Note written; {result_data.payload.get('total_notes', '?')} notes in total"

        ui_messages = result(safe_intent, metrics, source=self.specialist_card.name, note=note)
        sent += await self._emit_ui(events, validator,ui_messages)

        self.audit.record(
            layer="a2ui",
            action="render",
            decision="allow",
            subject=subject,
            reason_code="OK",
            detail={
                "messages": sent,
                "surfaces": ["main", "insights"],
                "source": self.specialist_card.name,
                "version": "1.0",
            },
        )
        await events.activity(
            message_id=f"guard-{skill.id}",
            activity_type="loop.twoGate",
            content={"decision": "allow", "reason_code": "OK", "scope": skill.required_scope},
        )
        await events.state({"guard": {"decision": "allow", "reason_code": "OK"}})
        await events.subagent_finished(self.specialist_card.name)
        await events.step_finished("delegate")
        return {"ok": True, "messages": sent}
