"""外部系统集成样例插件包。

All domain logic is pure/in-memory: it reads no env secrets and touches no
resources outside the platform SPI. AI adjudication returns a result mapping
that the platform envelope assembler turns into the four-element contract.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ...components.envelope import assemble_envelope
from ...contracts.answer import AIAnswerEnvelope
from ...errors import PLUGIN_INVALID, LoopError
from ...plugins.manifest import PluginManifest, validate_manifest_mapping
from . import adapters, assets, duty, fault, graph, inspection, knowledge

ASSET_KINDS = assets.KINDS
DUTY = duty
FAULT = fault
INSPECTION = inspection
GRAPH = graph
KNOWLEDGE = knowledge
ADAPTERS = adapters

MANIFEST_PATH = Path(__file__).resolve().parents[4] / "plugins" / "ext-integrations" / "plugin.manifest.json"


def load_manifest() -> PluginManifest:
    """Load and validate the shipped plugin manifest."""
    if not MANIFEST_PATH.exists():
        raise LoopError(PLUGIN_INVALID, "ext-integrations manifest not found")
    import json

    return validate_manifest_mapping(json.loads(MANIFEST_PATH.read_text(encoding="utf-8")))


def adjudicate(intent: str, *, skill_id: str = "ops.fault-detect") -> AIAnswerEnvelope:
    """Rule-based fault localisation: rule-based adjudication mapped to the four elements."""
    if skill_id == "ops.inspection":
        result = inspection.judge(intent)
    elif skill_id == "ops.graph":
        result = graph.judge(intent)
    else:
        result = fault.judge(intent)
    return assemble_envelope(
        answer_id=f"ans-{skill_id.replace('.', '-')}",
        result=result,
        generated_by="plugin:ext-integrations",
    )


def install(runtime: Any) -> str:
    """Register this plugin into a Runtime and wire domain dispatch.

    Returns the plugin id. Idempotent: re-installing an already registered plugin
    is a no-op. The dispatcher builds a four-element envelope and stores it on the
    runtime's answer registry; it never accesses resources directly (双门不变量).
    """
    manifest = load_manifest()
    if runtime.plugins is not None and not any(p.id == manifest.id for p in runtime.plugins.all()):
        runtime.plugins.register(manifest)
    if runtime.ledger is not None:
        for kind in ASSET_KINDS:
            runtime.ledger.register_kind(kind)

    async def dispatch(skill: Any, intent: str, token: str, events: Any) -> dict[str, Any]:
        answer = adjudicate(intent, skill_id=getattr(skill, "id", "ops.fault-detect"))
        # The orchestrator owns gating, registration and emission: a low-confidence
        # answer must not reach the answer registry or the UI before a human decides.
        return {
            "envelope": answer,
            "result": {
                "ok": True,
                "tool": f"plugin:{getattr(skill, 'id', 'integrations')}",
                "payload": answer.to_dict(),
                "reason_code": "OK",
                "message": "",
            },
        }

    if runtime.orchestrator is not None:
        from ...app_platform import resolve_card

        runtime.orchestrator.skill_resolver = lambda intent: resolve_card(runtime)
        runtime.orchestrator.plugin_dispatch = dispatch
    return manifest.id
