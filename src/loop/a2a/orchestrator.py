"""A2A Orchestrator: receive intent -> discover capability -> delegate -> aggregate -> UI messages.

Capability constraint: only skills explicitly declared on the specialist Card may be delegated;
undeclared means CAPABILITY_DENIED.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, TypeAlias

from ..audit import AuditLog, redact
from ..a2ui.generator import UiGenerator
from .cards import AgentCard, choose_skill
from .specialist import SpecialistAgent

Emit: TypeAlias = Callable[[str, dict[str, Any]], Awaitable[None]]


@dataclass
class Orchestrator:
    card: AgentCard
    specialist: SpecialistAgent
    specialist_card: AgentCard
    audit: AuditLog

    async def handle(
        self, *, intent: str, token: str, peer_key: str, emit: Emit
    ) -> dict[str, Any]:
        generator = UiGenerator()
        subject = redact(peer_key, "peer")
        safe_intent = (intent or "").strip()

        self.audit.record(
            layer="a2a",
            action="orchestrator_receive",
            decision="allow",
            subject=subject,
            reason_code="OK",
            detail={"agent": self.card.name, "intent": safe_intent[:80]},
        )

        await emit("a2ui.create", generator.thinking(safe_intent).model_dump(mode="json"))

        skill = choose_skill(self.specialist_card, safe_intent)
        if skill is None:
            await emit(
                "a2ui.update",
                generator.denied("CAPABILITY_DENIED", "Specialist has not declared a skill for this intent").model_dump(
                    mode="json"
                ),
            )
            self.audit.record(
                layer="a2a",
                action="delegate",
                decision="deny",
                subject=subject,
                reason_code="CAPABILITY_DENIED",
                detail={"target": self.specialist_card.name},
            )
            await emit("done", {"ok": False, "reason_code": "CAPABILITY_DENIED"})
            return {"ok": False, "reason_code": "CAPABILITY_DENIED"}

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

        result = await self.specialist.run(skill, safe_intent, token)

        if not result.ok:
            self.audit.record(
                layer="a2a",
                action="delegate_result",
                decision="deny",
                subject=subject,
                reason_code=result.reason_code,
                detail={"skill": skill.id, "tool": result.tool},
            )
            await emit(
                "a2ui.update",
                generator.denied(
                    result.reason_code, result.message or "Resource access failed"
                ).model_dump(mode="json"),
            )
            await emit("done", {"ok": False, "reason_code": result.reason_code})
            return {"ok": False, "reason_code": result.reason_code}

        metrics = list(result.payload.get("metrics") or [])
        note = None
        if result.tool == "loop.write_note":
            count = result.payload.get("total_notes", "?")
            note = f"Note written; {count} notes in total"

        messages = generator.result(
            safe_intent, metrics, source=self.specialist_card.name, note=note
        )
        for message in messages:
            await emit(f"a2ui.{message.op}", message.model_dump(mode="json"))

        self.audit.record(
            layer="a2ui",
            action="render",
            decision="allow",
            subject=subject,
            reason_code="OK",
            detail={"messages": len(messages), "source": self.specialist_card.name},
        )
        await emit("done", {"ok": True, "messages": len(messages)})
        return {"ok": True}
