"""HTTP endpoints for the harness self-optimization subsystem."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..errors import HARNESS_INVALID, HARNESS_NOT_FOUND, LoopError
from ..runtime import Runtime
from .engine import OptimizationRequest
from .executor import Sample, Task
from .library import read_entries, retrieve

SessionGuard = Callable[[Runtime, Request], Any]


def _http(exc: LoopError) -> HTTPException:
    return HTTPException(status_code=exc.http_status, detail=exc.to_payload())


def _task_from(body: Any) -> Task:
    if not isinstance(body, dict) or not isinstance(body.get("task_id"), str) or not isinstance(body.get("samples"), list):
        raise LoopError(HARNESS_INVALID, "harness task requires task_id and samples")
    samples: list[Sample] = []
    for item in body["samples"]:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("id"), str)
            or not isinstance(item.get("expected"), str)
        ):
            raise LoopError(HARNESS_INVALID, "harness sample requires id and expected")
        samples.append(Sample(id=item["id"], expected=item["expected"], context=str(item.get("context", ""))))
    category = body.get("category", "general")
    return Task(task_id=body["task_id"], samples=tuple(samples), category=str(category))


def _request_from(body: dict[str, Any]) -> OptimizationRequest:
    settings_hint = body.get("auto_approve", False)
    if not isinstance(settings_hint, bool):
        raise LoopError(HARNESS_INVALID, "auto_approve must be a boolean")
    return OptimizationRequest(
        task=_task_from(body),
        k=int(body.get("k", 1)),
        mode=str(body.get("mode", "parallel")),
        rounds=int(body.get("rounds", 1)),
        threshold=float(body.get("threshold", 0.01)),
        min_valid_ratio=float(body.get("min_valid_ratio", 0.8)),
        max_metric_drop=float(body.get("max_metric_drop", 0.05)),
        max_concurrency=int(body.get("max_concurrency", 4)),
        auto_approve=settings_hint,
    )


def create_router(runtime: Runtime, require_session: SessionGuard) -> APIRouter:
    router = APIRouter()

    def _engine() -> Any:
        if runtime.harness_engine is None or runtime.harness_store is None:
            raise HTTPException(
                status_code=503,
                detail={"code": HARNESS_NOT_FOUND, "message": "harness subsystem unavailable"},
            )
        return runtime.harness_engine

    @router.get("/api/harness/status")
    async def harness_status() -> dict[str, Any]:
        if runtime.harness_store is None:
            return {"enabled": False, "versions": [], "current": None}
        return {
            "enabled": True,
            "provider": runtime.settings.harness_llm_provider,
            "mode": runtime.settings.harness_mode,
            "k": runtime.settings.harness_k,
            "versions": list(runtime.harness_store.list_versions()),
            "current": runtime.harness_store.current_version(),
            "experience_entries": len(read_entries(runtime.harness_store)),
        }

    @router.get("/api/harness/versions")
    async def harness_versions() -> dict[str, Any]:
        store = runtime.harness_store
        if store is None:
            return {"versions": []}
        return {"versions": list(store.list_versions())}

    @router.get("/api/harness/versions/{version}")
    async def harness_version(version: str) -> dict[str, Any]:
        store = runtime.harness_store
        if store is None:
            raise HTTPException(status_code=503, detail={"code": HARNESS_NOT_FOUND, "message": "harness unavailable"})
        try:
            return store.load_version(version).to_dict()
        except LoopError as exc:
            raise _http(exc) from exc

    @router.get("/api/harness/experience")
    async def harness_experience(category: str = "") -> dict[str, Any]:
        store = runtime.harness_store
        if store is None:
            return {"entries": []}
        entries = read_entries(store)
        if category:
            entries = retrieve(entries, category)
        return {"entries": [entry.to_dict() for entry in entries]}

    @router.get("/api/harness/runs/{run_id}")
    async def harness_run(run_id: str) -> dict[str, Any]:
        try:
            return _engine().get_run(run_id).to_dict()
        except LoopError as exc:
            raise _http(exc) from exc

    @router.post("/api/harness/optimize")
    async def harness_optimize(request: Request) -> dict[str, Any]:
        require_session(runtime, request)
        engine = _engine()
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail={"code": HARNESS_INVALID, "message": "invalid JSON"}) from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail={"code": HARNESS_INVALID, "message": "body must be an object"})
        try:
            run = await engine.optimize(_request_from(body))
        except (LoopError, ValueError, TypeError) as exc:
            if isinstance(exc, LoopError):
                raise _http(exc) from exc
            raise HTTPException(status_code=400, detail={"code": HARNESS_INVALID, "message": "invalid optimization parameters"}) from exc
        return run.to_dict()

    @router.post("/api/harness/versions/{version}/promote")
    async def harness_promote(version: str, request: Request) -> dict[str, Any]:
        require_session(runtime, request)
        store = runtime.harness_store
        if store is None:
            raise HTTPException(status_code=503, detail={"code": HARNESS_NOT_FOUND, "message": "harness unavailable"})
        try:
            promoted = store.set_current(version)
        except LoopError as exc:
            raise _http(exc) from exc
        runtime.audit.record("harness", "promote", "allow", version, "OK", {"version": promoted})
        return {"version": promoted, "status": "promoted"}

    return router
