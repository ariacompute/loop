"""Task-level and harness-level recursion orchestration (Harness² engine)."""

from __future__ import annotations

import asyncio
import itertools
from dataclasses import dataclass

from ..audit import AuditLog, fingerprint, utc_now
from ..components.workflow import BEFORE_INGEST, Workflow
from ..contracts.answer import AIAnswerEnvelope, Conclusion, EvidenceRef
from ..errors import HARNESS_INVALID, HARNESS_RUN_NOT_FOUND, NO_GAIN, LoopError
from .components import DEFAULT_MAX_CHARS, Harness, HarnessPatch
from .executor import ExecutionEvidence, Executor, Task, is_improvement
from .improvements import compose, propose, reflect
from .library import ExperienceEntry, ExperienceIndexer, append_experience, read_entries, retrieve
from .llm import LLMProvider
from .versions import HarnessStore

MODES = ("parallel", "serial")
ROLES = ("inv", "dom")


@dataclass(frozen=True)
class OptimizationRequest:
    task: Task
    base: Harness | None = None
    k: int = 1
    mode: str = "parallel"
    rounds: int = 1
    threshold: float = 0.01
    min_valid_ratio: float = 0.8
    max_metric_drop: float = 0.05
    max_concurrency: int = 4
    auto_approve: bool = False


@dataclass(frozen=True)
class RoundRecord:
    round: int
    base: ExecutionEvidence
    candidates: dict[str, ExecutionEvidence]
    composed: ExecutionEvidence
    patches: dict[str, tuple[HarnessPatch, ...]]
    adopted: bool
    reason_code: str
    version: str

    def to_dict(self) -> dict[str, object]:
        return {
            "round": self.round,
            "base": self.base.to_dict(),
            "candidates": {role: item.to_dict() for role, item in self.candidates.items()},
            "composed": self.composed.to_dict(),
            "patches": {role: [patch.to_dict() for patch in items] for role, items in self.patches.items()},
            "adopted": self.adopted,
            "reason_code": self.reason_code,
            "version": self.version,
        }


@dataclass(frozen=True)
class OptimizationRun:
    run_id: str
    task_id: str
    status: str
    rounds: tuple[RoundRecord, ...]
    final_version: str
    base_version: str

    def to_dict(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "task_id": self.task_id,
            "status": self.status,
            "base_version": self.base_version,
            "final_version": self.final_version,
            "rounds": [item.to_dict() for item in self.rounds],
        }


def adoption_envelope(
    run_id: str, version: str, before: ExecutionEvidence, after: ExecutionEvidence
) -> AIAnswerEnvelope:
    """Wrap the adoption decision in the four-element envelope with gate flags."""
    delta = after.f1 - before.f1
    return AIAnswerEnvelope(
        answer_id=f"harness-{fingerprint(run_id)}",
        conclusion=Conclusion(text=f"Adopt harness {version}", category="harness"),
        evidence=(
            EvidenceRef(
                ref=f"harness:{version}",
                snippet=f"f1 {before.f1:.4f} -> {after.f1:.4f}",
                source="harness-engine",
            ),
        ),
        confidence=min(1.0, max(0.0, delta * 10)),
        generated_by="harness-engine",
        degraded=after.valid_samples < after.total_samples,
        created_at=utc_now(),
    )


class HarnessEngine:
    """Runs the reference → propose → probe → compose → select → reflect loop."""

    def __init__(
        self,
        *,
        store: HarnessStore,
        provider: LLMProvider,
        executor: Executor,
        audit: AuditLog | None = None,
        indexer: ExperienceIndexer | None = None,
        max_chars: int = DEFAULT_MAX_CHARS,
    ) -> None:
        self.store = store
        self.provider = provider
        self.executor = executor
        self.audit = audit
        self.indexer = indexer
        self.max_chars = max_chars
        self._runs: dict[str, OptimizationRun] = {}
        self._counter = itertools.count(1)

    def _audit(
        self,
        action: str,
        decision: str,
        run_id: str,
        reason_code: str,
        detail: dict[str, object] | None = None,
    ) -> None:
        if self.audit is not None:
            self.audit.record(
                layer="harness",
                action=action,
                decision=decision,
                subject=fingerprint(run_id),
                reason_code=reason_code,
                detail=detail,
            )

    async def _run_limited(self, semaphore: asyncio.Semaphore, task: Task, harness: Harness) -> ExecutionEvidence:
        async with semaphore:
            return await self.executor.run(task, harness)

    async def _probe_candidate(
        self,
        *,
        request: OptimizationRequest,
        run_id: str,
        harness: Harness,
        base: ExecutionEvidence,
        semaphore: asyncio.Semaphore,
        experiences: tuple[ExperienceEntry, ...],
        role: str,
        index: int,
    ) -> tuple[str, int, tuple[HarnessPatch, ...], ExecutionEvidence]:
        patches = await propose(
            self.provider,
            role=role,
            harness=harness,
            evidence=base,
            task=request.task,
            index=index,
            experiences=retrieve(experiences, request.task.category),
            max_chars=self.max_chars,
        )
        candidate = harness.clone(version=f"{harness.version}-{role}{index}").apply(patches)
        evidence = await self._run_limited(semaphore, request.task, candidate)
        self._audit(
            "probe",
            "allow",
            run_id,
            "OK",
            {"round": role, "candidate": index, "f1": evidence.f1},
        )
        return role, index, patches, evidence

    async def _probe_roles(
        self,
        *,
        request: OptimizationRequest,
        run_id: str,
        harness: Harness,
        base: ExecutionEvidence,
        semaphore: asyncio.Semaphore,
        experiences: tuple[ExperienceEntry, ...],
    ) -> dict[str, tuple[tuple[HarnessPatch, ...], ExecutionEvidence]]:
        jobs = [
            self._probe_candidate(
                request=request,
                run_id=run_id,
                harness=harness,
                base=base,
                semaphore=semaphore,
                experiences=experiences,
                role=role,
                index=index,
            )
            for role in ROLES
            for index in range(request.k)
        ]
        if request.mode == "parallel":
            outcomes = list(await asyncio.gather(*jobs))
        else:
            outcomes = []
            for job in jobs:
                outcomes.append(await job)

        grouped: dict[str, list[tuple[int, tuple[HarnessPatch, ...], ExecutionEvidence]]] = {
            role: [] for role in ROLES
        }
        for role, index, patches, evidence in outcomes:
            grouped[role].append((index, patches, evidence))
        best: dict[str, tuple[tuple[HarnessPatch, ...], ExecutionEvidence]] = {}
        for role in ROLES:
            selected = max(
                grouped[role],
                key=lambda item: (item[2].f1, item[2].valid_samples, -item[0]),
            )
            best[role] = (selected[1], selected[2])
        return best

    async def _compose_variant(
        self,
        *,
        request: OptimizationRequest,
        run_id: str,
        harness: Harness,
        candidate_patches: tuple[tuple[HarnessPatch, ...], ...],
        probe_evidence: tuple[ExecutionEvidence, ...],
        semaphore: asyncio.Semaphore,
        round_no: int,
        index: int,
    ) -> tuple[Harness, ExecutionEvidence]:
        successor = await compose(
            self.provider,
            harness=harness,
            candidates=candidate_patches,
            evidence=probe_evidence,
            task=request.task,
            index=index,
            max_chars=self.max_chars,
        )
        evidence = await self._run_limited(semaphore, request.task, successor)
        self._audit(
            "compose",
            "allow",
            run_id,
            "OK",
            {"round": round_no, "variant": index, "f1": evidence.f1},
        )
        return successor, evidence

    async def optimize(self, request: OptimizationRequest) -> OptimizationRun:
        """Execute one or more optimization rounds and return the full evidence trail."""
        if request.k < 1 or request.k > 5:
            raise LoopError(HARNESS_INVALID, "k must be between 1 and 5", 400, {"k": request.k})
        if request.mode not in MODES:
            raise LoopError(HARNESS_INVALID, "unknown recursion mode", 400, {"mode": request.mode})
        if request.rounds < 1:
            raise LoopError(HARNESS_INVALID, "rounds must be positive", 400, {"rounds": request.rounds})
        if request.max_concurrency < 1:
            raise LoopError(HARNESS_INVALID, "max_concurrency must be positive")

        task = request.task
        run_id = f"run-{next(self._counter)}-{fingerprint(task.task_id)}"
        current = request.base or self.store.load_base()
        base_version = current.version
        self.store.save_version(current)
        experiences = read_entries(self.store)
        semaphore = asyncio.Semaphore(request.max_concurrency)
        records: list[RoundRecord] = []

        for round_no in range(1, request.rounds + 1):
            base = await self._run_limited(semaphore, task, current)
            self._audit("base", "allow", run_id, "OK", {"round": round_no, "f1": base.f1})

            selected = await self._probe_roles(
                request=request,
                run_id=run_id,
                harness=current,
                base=base,
                semaphore=semaphore,
                experiences=experiences,
            )
            candidate_patches = tuple(selected[role][0] for role in ROLES)
            probe_evidence = tuple(selected[role][1] for role in ROLES)

            variants = request.k if request.mode == "parallel" else 1
            compose_jobs = [
                self._compose_variant(
                    request=request,
                    run_id=run_id,
                    harness=current,
                    candidate_patches=candidate_patches,
                    probe_evidence=probe_evidence,
                    semaphore=semaphore,
                    round_no=round_no,
                    index=index,
                )
                for index in range(variants)
            ]
            if request.mode == "parallel":
                composed_results = list(await asyncio.gather(*compose_jobs))
            else:
                composed_results = []
                for job in compose_jobs:
                    composed_results.append(await job)
            successor, composed = max(composed_results, key=lambda item: (item[1].f1, item[1].valid_samples))

            version = ""
            note = ""
            envelope = adoption_envelope(run_id, successor.digest(), base, composed)
            if envelope.requires_gate() and not request.auto_approve:
                adopted = False
                reason_code = "GATE_REQUIRED"
                self._audit("adopt", "deny", run_id, reason_code, {"round": round_no})
            elif not is_improvement(
                base,
                composed,
                threshold=request.threshold,
                min_valid_ratio=request.min_valid_ratio,
                max_metric_drop=request.max_metric_drop,
            ):
                adopted = False
                reason_code = NO_GAIN
                self._audit("adopt", "deny", run_id, reason_code, {"round": round_no})
            else:
                version = f"h-r{round_no}-{successor.digest()}"
                workflow = Workflow(task_id=run_id, audit=self.audit)
                workflow.start()
                workflow.evaluate_gate(BEFORE_INGEST, approved=True, auto_approve=request.auto_approve)
                workflow.finish()
                promoted = successor.clone(version=version)
                self.store.save_version(promoted)
                self.store.set_current(version)
                current = promoted
                adopted = True
                reason_code = "OK"
                self._audit("adopt", "allow", run_id, reason_code, {"round": round_no, "version": version})

            note = await reflect(
                self.provider,
                task=task,
                base=base,
                candidates=probe_evidence,
                composed=composed,
                adopted=adopted,
                version=version,
                max_chars=self.max_chars,
            )
            self._audit(
                "reflect",
                "allow" if adopted else "deny",
                run_id,
                reason_code,
                {"round": round_no, "note_chars": len(note)},
            )
            if adopted:
                entry = ExperienceEntry(
                    id=f"exp-{fingerprint(f'{run_id}:{round_no}')}",
                    title=f"Harness gain on {task.category}",
                    body=note,
                    applies_to=task.category,
                    harness_version=version,
                    evidence_ref=f"harness:{version}",
                )
                experiences = append_experience(self.store, entry)
                if self.indexer is not None:
                    self.indexer.index(entry)
                    self.indexer.index_run(run_id, version, adopted)

            records.append(
                RoundRecord(
                    round=round_no,
                    base=base,
                    candidates={role: selected[role][1] for role in ROLES},
                    composed=composed,
                    patches={role: selected[role][0] for role in ROLES},
                    adopted=adopted,
                    reason_code=reason_code,
                    version=version,
                )
            )

        status = "completed" if any(item.adopted for item in records) else "retained"
        run = OptimizationRun(
            run_id=run_id,
            task_id=task.task_id,
            status=status,
            rounds=tuple(records),
            final_version=current.version,
            base_version=base_version,
        )
        self._runs[run_id] = run
        if self.indexer is not None and not run.rounds[-1].adopted:
            self.indexer.index_run(run_id, current.version, False)
        return run

    def get_run(self, run_id: str) -> OptimizationRun:
        run = self._runs.get(run_id)
        if run is None:
            raise LoopError(HARNESS_RUN_NOT_FOUND, "harness run not found", 404, {"run_id": run_id})
        return run

    def list_runs(self) -> tuple[str, ...]:
        return tuple(self._runs)
