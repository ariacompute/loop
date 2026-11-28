"""Helpers shared by the platform API routes in app.py.

Kept separate so app.py stays a composition layer: no business decisions live
here, only retrieval of in-memory platform state from the Runtime.
"""

from __future__ import annotations

from .components import InspectionService
from .contracts import AIAnswerEnvelope
from .runtime import Runtime


def inspection_service(runtime: Runtime) -> InspectionService:
    if runtime.inspections is None:
        return InspectionService()
    return runtime.inspections


def get_answer(runtime: Runtime, answer_id: str) -> AIAnswerEnvelope | None:
    if runtime.answers is None:
        return None
    return runtime.answers.get(answer_id)


def put_answer(runtime: Runtime, answer: AIAnswerEnvelope) -> None:
    if runtime.answers is None:
        runtime.answers = {}
    runtime.answers[answer.answer_id] = answer


def resolve_card(runtime: Runtime) -> object:
    """Return the plugin-merged AgentCard for skill discovery."""
    if runtime.plugins is None:
        return runtime.orchestrator_card
    return runtime.plugins.merge_card(runtime.orchestrator_card)


async def dispatch_plugin(skill: object, intent: str, token: str, events: object) -> dict:
    """Default plugin dispatcher.

    A concrete plugin package overrides this via ``runtime.orchestrator.plugin_dispatch``.
    The default builds a structured result that the orchestrator renders as a
    four-element envelope; it never touches a resource directly (双门不变量).
    """
    from .components.envelope import assemble_envelope

    answer = assemble_envelope(
        answer_id=f"ans-{getattr(skill, 'id', 'plugin').replace('.', '-')}",
        result={
            "text": f"插件技能 {getattr(skill, 'id', 'unknown')} 已执行（内存 mock）",
            "reasoning": [f"意图：{intent[:120]}"],
            "confidence": 0.75,
            "generated": True,
            "degraded": True,
        },
        generated_by="plugin:mock",
    )
    tool_name = f"plugin:{getattr(skill, 'id', 'unknown')}"
    return {
        "envelope": answer,
        "result": {
            "ok": True,
            "tool": tool_name,
            "payload": {},
            "reason_code": "OK",
        },
        "tool": tool_name,
    }
