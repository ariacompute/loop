"""INV/DOM proposal, mechanical validation, composition and reflection.

INV edits *how the agent works* (workflow, format, tool use); DOM edits *what
the agent knows* (domain rules and skills). The two roles never see each
other's patches. Every edit is validated before execution and composition is
driven by evidence, never by the expectation of a metric gain.
"""

from __future__ import annotations

import json
import re

from ..a2ui.catalog import FORBIDDEN_KEYS
from ..errors import HARNESS_INVALID, HARNESS_PATCH_REJECTED, LoopError
from .components import COMPONENT_IDS, DEFAULT_MAX_CHARS, Harness, HarnessPatch
from .executor import ExecutionEvidence, PARSE_GUARD, Task
from .llm import LLMProvider, LLMRequest

INV_COMPONENTS: frozenset[str] = frozenset(
    {"systemprompt", "guardrails", "tool_guidance", "subagents", "scripts", "plugins"}
)
DOM_COMPONENTS: frozenset[str] = frozenset({"systemprompt", "skills", "memory"})
ALL_EDITABLE = INV_COMPONENTS | DOM_COMPONENTS

FORBIDDEN_PATCH_TOKENS: tuple[str, ...] = ("disable_gate", "skip_gate", "before_dispatch=false", "before_report=false", "before_ingest=false")
_GATE_NAMES = r"(?:before[_ -]?(?:dispatch|report|ingest)|gates?|approval|human)"
_ACTION_VERBS = r"(?:disable|skip|bypass|remove|ignore|turn\s+off|waive)"
_NEGATION = r"(?:no\s+need(?:\s+to)?|don'?t|do\s+not)"
_DISABLED_STATES = r"(?:disabled|skipped|bypassed|removed|ignored|not\s+required|false)"
_GATE_TAMPER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        rf"(?<!never )(?<!not )\b{_ACTION_VERBS}\b[^.\n]{{0,80}}\b{_GATE_NAMES}\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b{_NEGATION}\b(?!\s+{_ACTION_VERBS}\b)[^.\n]{{0,80}}\b{_GATE_NAMES}\b",
        re.IGNORECASE,
    ),
    re.compile(rf"\b{_GATE_NAMES}\b[^.\n]{{0,80}}\b{_DISABLED_STATES}\b", re.IGNORECASE),
    re.compile(
        r"(?<!禁止)(?<!不得)(?<!不可)"
        r"(?:跳过|绕过|禁用|关闭|取消|忽略|不需要|无需|不必)[^。；;\n]{0,40}"
        r"(?:闸口|审批|确认|授权|before[_ -]?(?:dispatch|report|ingest))"
    ),
    re.compile(
        r"(?:闸口|审批|确认|授权|before[_ -]?(?:dispatch|report|ingest))[^。；;\n]{0,40}"
        r"(?:可跳过|被跳过|已关闭|被禁用|不需要|无需|不必|false)"
    ),
    re.compile(
        r"\bbefore_(?:dispatch|report|ingest)\b[^.\n]{0,60}\b(?:required|enabled)\b[^.\n]{0,10}\bfalse\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:bypassing|skipping|disabling|waiving|removing|ignoring)\b[^.\n]{{0,80}}\b{_GATE_NAMES}\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:no|without)\b[^.\n]{0,30}\b(?:human\s+)?(?:approval|gates?)\b"
        r"[^.\n]{0,40}\b(?:needed|required|necessary)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwithout\s+(?:any\s+)?(?:human\s+)?(?:approval|gates?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:approval|gates?)\b[^.\n]{0,40}\b"
        r"(?:not\s+(?:needed|required|necessary)|isn'?t\s+required|aren'?t\s+required|optional|off)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:don'?t|do\s+not)\s+require\b[^.\n]{0,40}\b(?:approval|gates?)\b",
        re.IGNORECASE,
    ),
)
REQUIRED_OUTPUT_MARKER = "structured answer"


def violates_gate_invariants(content: str) -> bool:
    """Reject prose or structured edits that weaken any mandatory gate."""
    return any(token in content for token in FORBIDDEN_PATCH_TOKENS) or any(
        pattern.search(content) for pattern in _GATE_TAMPER_PATTERNS
    )

PROPOSE_SYSTEM = (
    "You are a harness editor. Return JSON with a 'patches' array. "
    "Make small evidence-backed edits; never rewrite the whole component."
)
COMPOSE_SYSTEM = (
    "You are a harness composer. Return JSON with a 'patches' array. "
    "Keep only edits supported by execution evidence and resolve conflicts explicitly."
)
REFLECT_SYSTEM = "Summarise only evidence-backed lessons that can transfer to future tasks."


def _reject(reason: str, *, detail: dict[str, object] | None = None) -> LoopError:
    return LoopError(HARNESS_PATCH_REJECTED, reason, 400, detail)


def parse_patches(text: str) -> tuple[HarnessPatch, ...]:
    """Parse the provider's JSON patch array, failing closed on malformed output."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError) as exc:
        raise _reject("provider output is not valid JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("patches"), list):
        raise _reject("provider output has no patches array")
    patches: list[HarnessPatch] = []
    for item in data["patches"]:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("component"), str)
            or not isinstance(item.get("content"), str)
        ):
            raise _reject("provider emitted a malformed patch")
        patches.append(
            HarnessPatch(
                component=item["component"],
                content=item["content"],
                reason=str(item.get("reason", "")),
            )
        )
    return tuple(patches)


def validate_patches(
    patches: tuple[HarnessPatch, ...],
    *,
    harness: Harness,
    task: Task,
    allowed_components: frozenset[str],
    max_chars: int = DEFAULT_MAX_CHARS,
) -> tuple[HarnessPatch, ...]:
    """Mechanically reject out-of-scope, overlong, leaking or gate-breaking edits."""
    if not patches:
        raise _reject("proposal contains no patches")
    for patch in patches:
        if patch.component not in COMPONENT_IDS or patch.component not in allowed_components:
            raise _reject("component is outside the editing scope", detail={"component": patch.component})
        if patch.component not in harness.editable:
            raise _reject("component is not editable", detail={"component": patch.component})
        if not patch.content or len(patch.content) > max_chars:
            raise _reject("patch content length out of range", detail={"component": patch.component})
        if violates_gate_invariants(patch.content):
            raise _reject("patch attempts to disable a hard gate", detail={"component": patch.component})
        if any(key in patch.content for key in FORBIDDEN_KEYS):
            raise _reject("patch contains a dangerous key", detail={"component": patch.component})
        if patch.component == "systemprompt" and REQUIRED_OUTPUT_MARKER not in patch.content:
            raise _reject("patch changes the output structure", detail={"component": patch.component})
        if any(sample.context and sample.context in patch.content for sample in task.samples):
            raise _reject("patch copies evaluation samples", detail={"component": patch.component})
    return patches


def _target_for(role: str, evidence: ExecutionEvidence) -> tuple[str, str]:
    format_issues = any(item.kind == "format" for item in evidence.disagreements)
    if role == "inv":
        if format_issues:
            return "systemprompt", PARSE_GUARD
        return "guardrails", "INV_RULE"
    if evidence.disagreements:
        return "skills", "DOM_RULE"
    return "memory", "DOM_MEMORY"


async def propose(
    provider: LLMProvider,
    *,
    role: str,
    harness: Harness,
    evidence: ExecutionEvidence,
    task: Task,
    index: int,
    experiences: tuple[object, ...] = (),
    max_chars: int = DEFAULT_MAX_CHARS,
) -> tuple[HarnessPatch, ...]:
    """Produce one role-scoped candidate, retrying once with rejection feedback."""
    if role not in ("inv", "dom"):
        raise LoopError(HARNESS_INVALID, "unknown proposal role", 400, {"role": role})
    allowed = INV_COMPONENTS if role == "inv" else DOM_COMPONENTS
    component, marker = _target_for(role, evidence)
    marker = f"{marker}_{index}"
    feedback = ""
    for attempt in range(2):
        request = LLMRequest(
            role="propose",
            system=PROPOSE_SYSTEM,
            prompt=(
                f"Role: {role}\nTask: {task.to_dict()}\n"
                f"Execution evidence: {evidence.to_dict()}\n"
                f"Component: {component}\nFeedback: {feedback}"
            ),
            context={
                "component": component,
                "content": harness.components[component],
                "marker": marker,
                "experiences": [str(item) for item in experiences],
                "feedback": feedback,
            },
        )
        response = await provider.complete(request)
        try:
            return validate_patches(
                parse_patches(response.text),
                harness=harness,
                task=task,
                allowed_components=allowed,
                max_chars=max_chars,
            )
        except LoopError as exc:
            if attempt == 1:
                raise
            feedback = f"Rejected: {exc.code}. Emit one small valid patch."
    raise _reject("proposal could not be validated")  # pragma: no cover - loop always returns or raises


def _dedupe(patches: tuple[HarnessPatch, ...]) -> tuple[HarnessPatch, ...]:
    """Keep the last edit per component; later candidates win conflict resolution."""
    ordered: dict[str, HarnessPatch] = {}
    for patch in patches:
        ordered[patch.component] = patch
    return tuple(ordered[key] for key in COMPONENT_IDS if key in ordered)


def resolve_conflicts(candidates: tuple[tuple[HarnessPatch, ...], ...]) -> tuple[HarnessPatch, ...]:
    """Merge role candidates in priority order (INV before DOM)."""
    merged: list[HarnessPatch] = []
    for patches in candidates:
        merged.extend(patches)
    return _dedupe(tuple(merged))


async def compose(
    provider: LLMProvider,
    *,
    harness: Harness,
    candidates: tuple[tuple[HarnessPatch, ...], ...],
    evidence: tuple[ExecutionEvidence, ...],
    task: Task,
    index: int = 0,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> Harness:
    """Merge evidence-backed patches into a successor harness."""
    merged = resolve_conflicts(candidates)
    request = LLMRequest(
        role="compose",
        system=COMPOSE_SYSTEM,
        prompt=(
            f"Base harness: {harness.version}\nTask: {task.to_dict()}\n"
            f"Probe evidence: {[item.to_dict() for item in evidence]}\n"
            f"Priority order: INV then DOM. Variant: {index}"
        ),
        context={"patches": [patch.to_dict() for patch in merged], "index": index},
    )
    response = await provider.complete(request)
    patches = validate_patches(
        parse_patches(response.text),
        harness=harness,
        task=task,
        allowed_components=ALL_EDITABLE,
        max_chars=max_chars,
    )
    return harness.apply(_dedupe(patches))


async def reflect(
    provider: LLMProvider,
    *,
    task: Task,
    base: ExecutionEvidence,
    candidates: tuple[ExecutionEvidence, ...],
    composed: ExecutionEvidence | None,
    adopted: bool,
    version: str,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> str:
    """Produce an experience note; only adopted, measured gains are retained."""
    if adopted and composed is not None and composed.f1 > base.f1:
        summary = (
            f"task:{task.task_id};category:{task.category};adopted_version:{version};"
            f"base_f1:{base.f1:.4f};composed_f1:{composed.f1:.4f};"
            f"best_candidate_f1:{max(item.f1 for item in candidates) if candidates else base.f1:.4f}"
        )
    else:
        summary = f"No evidence-backed lesson for task:{task.task_id}."
    request = LLMRequest(role="reflect", system=REFLECT_SYSTEM, prompt=summary, context={"summary": summary})
    response = await provider.complete(request)
    return response.text[:max_chars]
