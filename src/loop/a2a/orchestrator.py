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
from ..audit import AuditLog, fingerprint, redact
from ..components.workflow import BEFORE_DISPATCH, BEFORE_INGEST, BEFORE_REPORT, Workflow
from ..contracts.answer import AIAnswerEnvelope
from ..errors import GATE_PENDING, PLUGIN_RESULT_INVALID, LoopError
from ..gates import GateDecisionStore
from .cards import AgentCard, AgentSkill, choose_skill
from .specialist import SpecialistAgent, SpecialistResult

# Plugin dispatch hook: (skill, intent, token, events) -> result payload.
PluginDispatch = Callable[[AgentSkill, str, str, AguiEventAdapter], Awaitable[dict[str, Any]]]


def _blocked_sink(answer: AIAnswerEnvelope) -> None:
    """Executable purity constraint: dispatch may not publish answers."""
    raise LoopError(PLUGIN_RESULT_INVALID, "plugin dispatch must not publish answers")


@dataclass
class Orchestrator:
    card: AgentCard
    specialist: SpecialistAgent
    specialist_card: AgentCard
    audit: AuditLog
    skill_resolver: Callable[[str], AgentCard] | None = None
    plugin_dispatch: PluginDispatch | None = None
    envelopes: dict[str, Any] = field(default_factory=dict)
    gate_store: GateDecisionStore | None = None
    answer_sink: Callable[[AIAnswerEnvelope], None] | None = None

    async def _emit_ui(
        self, events: AguiEventAdapter, validator: Any, messages: list[dict[str, Any]]
    ) -> int:
        validated = validate_messages(messages, validator)
        await events.a2ui(validated)
        return len(validated)

    @staticmethod
    def _as_envelope(value: Any) -> AIAnswerEnvelope | None:
        if value is None:
            return None
        if isinstance(value, AIAnswerEnvelope):
            return value
        if isinstance(value, dict):
            return AIAnswerEnvelope.model_validate(value)
        return None

    @staticmethod
    def _as_result(
        value: Any, skill: AgentSkill, fallback_payload: dict[str, Any]
    ) -> SpecialistResult:
        """Normalise plugin results so callers never need to handle a raw dict."""
        if isinstance(value, SpecialistResult):
            return value
        if isinstance(value, dict):
            return SpecialistResult(
                ok=bool(value.get("ok", True)),
                tool=str(value.get("tool") or f"plugin:{skill.id}"),
                payload=dict(value.get("payload") or fallback_payload),
                reason_code=str(value.get("reason_code") or "OK"),
                message=str(value.get("message") or ""),
            )
        raise LoopError(
            PLUGIN_RESULT_INVALID,
            "plugin result must be a SpecialistResult or a structured mapping",
        )

    async def _evaluate_gate(
        self,
        workflow: Workflow,
        gate: str,
        envelope: AIAnswerEnvelope | None,
        events: AguiEventAdapter,
        *,
        task_id: str,
        subject: str,
    ) -> None:
        """Evaluate one mandatory gate; low-confidence/degraded output needs a human."""
        requires_gate = envelope is not None and envelope.requires_gate()
        # Register the decision slot before advertising GATE_PENDING: a client may
        # react to the event immediately, and an unregistered gate must never be
        # approvable (or give the impression of being approvable).
        store = self.gate_store if task_id else None
        if requires_gate and store is not None:
            store.request(task_id, gate, subject)
            await events.gate(gate, passed=False, reason_code=GATE_PENDING, task_id=task_id)

        approved = True
        if requires_gate:
            if store is None:
                approved = False
            else:
                approved = await store.wait(task_id, gate, subject)
                if approved:
                    await events.gate(gate, passed=True, reason_code="OK", task_id=task_id)

        try:
            workflow.evaluate_gate(
                gate, approved=approved, requires_gate=requires_gate, auto_approve=False
            )
        except LoopError:
            if requires_gate:
                await events.gate(gate, passed=False, reason_code="GATE_REQUIRED", task_id=task_id)
            raise

    async def handle(
        self,
        *,
        intent: str,
        token: str,
        peer_key: str,
        events: AguiEventAdapter,
        task_id: str = "",
        subject: str = "",
        scopes: tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        audit_subject = redact(peer_key, "peer")
        gate_subject = subject or peer_key
        safe_intent = (intent or "").strip()
        validator = create_message_processor()
        workflow = Workflow(task_id=task_id or "agui-direct", audit=self.audit)
        workflow.start()

        async def gate_denied(reason_code: str, message: str) -> dict[str, Any]:
            nonlocal sent
            self.audit.record(
                layer="a2a",
                action="gate",
                decision="deny",
                subject=audit_subject,
                reason_code=reason_code,
                detail={"task_id": fingerprint(task_id), "skill": skill.id},
            )
            sent += await self._emit_ui(events, validator, denied(reason_code, message))
            self.audit.record(
                layer="a2ui",
                action="render",
                decision="allow",
                subject=audit_subject,
                reason_code=reason_code,
                detail={"messages": sent, "surface": "main", "version": "1.0"},
            )
            await events.subagent_error(self.specialist_card.name, message, reason_code)
            await events.step_finished("delegate")
            return {"ok": False, "reason_code": reason_code, "messages": sent}

        self.audit.record(
            layer="a2a",
            action="orchestrator_receive",
            decision="allow",
            subject=audit_subject,
            reason_code="OK",
            detail={"agent": self.card.name, "intent": safe_intent[:80]},
        )
        await events.step_started("delegate")
        await events.subagent_started(self.specialist_card.name, "A2A skill delegation")
        sent = await self._emit_ui(events, validator, thinking(safe_intent))

        active_card = (
            self.skill_resolver(safe_intent) if self.skill_resolver else self.specialist_card
        )
        skill = choose_skill(active_card, safe_intent, granted_scopes=scopes)
        if skill is None:
            self.audit.record(
                layer="a2a",
                action="delegate",
                decision="deny",
                subject=audit_subject,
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
                subject=audit_subject,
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
            subject=audit_subject,
            reason_code="OK",
            detail={
                "skill": skill.id,
                "target": self.specialist_card.name,
                "required_scope": skill.required_scope,
            },
        )
        await events.reasoning(f"Selected skill {skill.id} from the specialist AgentCard.")

        envelope: AIAnswerEnvelope | None = None
        if skill.plugin_of and self.plugin_dispatch is not None:
            # Enforce the "pure prepare" contract instead of relying on a comment:
            # dispatch may compute an envelope, but may not publish it or mutate
            # the answer registry before every gate has passed.
            before = set(self.envelopes)
            original_sink = self.answer_sink
            self.answer_sink = _blocked_sink
            try:
                plugin_payload = await self.plugin_dispatch(skill, safe_intent, token, events)
            finally:
                self.answer_sink = original_sink
            added = set(self.envelopes) - before
            if added:
                for answer_id in added:
                    self.envelopes.pop(answer_id, None)
                raise LoopError(PLUGIN_RESULT_INVALID, "plugin dispatch mutated platform state")
            envelope = self._as_envelope(plugin_payload.get("envelope"))
            safe_payload = {k: v for k, v in plugin_payload.items() if k != "envelope"}
            result_data = self._as_result(plugin_payload.get("result"), skill, safe_payload)
            try:
                await self._evaluate_gate(
                    workflow, BEFORE_DISPATCH, envelope, events, task_id=task_id, subject=gate_subject
                )
                await self._evaluate_gate(
                    workflow, BEFORE_INGEST, envelope, events, task_id=task_id, subject=gate_subject
                )
                await self._evaluate_gate(
                    workflow, BEFORE_REPORT, envelope, events, task_id=task_id, subject=gate_subject
                )
            except LoopError as exc:
                return await gate_denied(exc.code, exc.message)
            if envelope is not None:
                if self.answer_sink is not None:
                    self.answer_sink(envelope)
                self.envelopes[envelope.answer_id] = envelope
                await events.envelope(envelope)
                sent += await self._emit_ui(events, validator, four_element(envelope))
        else:
            try:
                await self._evaluate_gate(
                    workflow, BEFORE_DISPATCH, None, events, task_id=task_id, subject=gate_subject
                )
            except LoopError as exc:
                return await gate_denied(exc.code, exc.message)
            result_data = await self.specialist.run(skill, safe_intent, token)
            try:
                await self._evaluate_gate(
                    workflow, BEFORE_INGEST, None, events, task_id=task_id, subject=gate_subject
                )
            except LoopError as exc:
                return await gate_denied(exc.code, exc.message)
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
                subject=audit_subject,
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
                subject=audit_subject,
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

        if envelope is None:
            try:
                await self._evaluate_gate(
                    workflow, BEFORE_REPORT, None, events, task_id=task_id, subject=gate_subject
                )
            except LoopError as exc:
                return await gate_denied(exc.code, exc.message)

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
            subject=audit_subject,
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
        workflow.finish()
        await events.subagent_finished(self.specialist_card.name)
        await events.step_finished("delegate")
        return {"ok": True, "messages": sent}
