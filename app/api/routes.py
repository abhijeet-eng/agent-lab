from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from app.agents.schemas import AskRequest, ExecutionRequest, WorkflowTemplate
from app.agents.tools import TOOL_CONTRACTS
from app.observability.metrics import metrics_response
from app.workflows.schedules import create_interval_schedule

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> dict[str, Any]:
    return {
        "status": "ready" if bool(request.app.state.db.pool) or not request.app.state.settings.production_mode else "degraded",
        "postgres": bool(request.app.state.db.pool),
        "redis": bool(request.app.state.cache.client),
        "temporal_mode": "temporal_with_direct_fallback",
        "llm_provider": request.app.state.settings.llm_provider,
        "llm_model": (
            request.app.state.settings.ollama_model
            if request.app.state.settings.llm_provider == "ollama"
            else request.app.state.settings.openai_model
        ),
        "production_mode": request.app.state.settings.production_mode,
        "allow_direct_executor_fallback": request.app.state.settings.allow_direct_executor_fallback,
        "strict_runtime": request.app.state.settings.strict_runtime,
    }


@router.get("/metrics")
async def metrics():
    return metrics_response()


@router.get("/ui")
async def ui() -> FileResponse:
    return FileResponse("ui-react/dist/index.html")


@router.get("/ui-static")
async def ui_static() -> FileResponse:
    return FileResponse("app/ui/index.html")


@router.get("/react")
async def react_ui() -> FileResponse:
    return FileResponse("ui-react/dist/index.html")


@router.post("/ask", response_model=None)
async def ask(
    payload: AskRequest,
    request: Request,
    wait: bool = Query(False),
) -> Any:
    try:
        if wait:
            return await request.app.state.runtime.handle_ask(payload)
        submitted = await request.app.state.runtime.submit_ask(payload)
        return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=submitted.model_dump(mode="json"))
    except Exception as exc:
        if exc.__class__.__name__ == "DependencyUnavailableError":
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "blocked",
                    "blocked_reason": str(exc),
                    "failed_gates": getattr(exc, "failed_gates", []),
                    "recovery_guidance": "Restore required dependencies or switch to explicit local mode.",
                },
            )
        if exc.__class__.__name__ == "BackpressureError":
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"status": "blocked", "blocked_reason": str(exc), "recovery_guidance": "Retry later."},
            )
        raise


@router.get("/ask/stream")
async def ask_stream(
    request: Request,
    query: str = Query(...),
    user_id: str = Query("demo-user"),
) -> StreamingResponse:
    async def event_stream():
        queue: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue()

        async def emit(event_type: str, data: dict[str, Any]) -> None:
            await queue.put((event_type, data))

        task = asyncio.create_task(
            request.app.state.runtime.handle_ask(AskRequest(query=query, user_id=user_id), emit)
        )
        while not task.done() or not queue.empty():
            try:
                event_type, data = await asyncio.wait_for(queue.get(), timeout=0.25)
                yield f"event: {event_type}\ndata: {json.dumps(data, default=str)}\n\n"
            except asyncio.TimeoutError:
                yield "event: heartbeat\ndata: {}\n\n"
        try:
            response = await task
            yield f"event: final\ndata: {response.model_dump_json()}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'error': str(exc)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/workflows")
async def workflows(request: Request) -> dict[str, Any]:
    templates = await request.app.state.registry.list()
    return {"workflows": [template.model_dump(mode="json") for template in templates]}


@router.get("/executions")
async def executions(request: Request) -> dict[str, Any]:
    return {"executions": request.app.state.recent_executions}


@router.get("/queries")
async def queries(request: Request) -> dict[str, Any]:
    artifacts = sorted(
        request.app.state.query_artifacts.values(),
        key=lambda item: item.get("request_id", ""),
        reverse=True,
    )
    return {
        "queries": [
            {
                "request_id": item.get("request_id"),
                "query": item.get("query"),
                "user_id": item.get("user_id"),
                "mode": item.get("mode"),
                "workflow_id": item.get("workflow", {}).get("workflow_id"),
                "summary": item.get("response", {}).get("result", {}).get("summary"),
                "event_count": len(item.get("events", [])),
            }
            for item in artifacts
        ]
    }


@router.get("/queries/{request_id}")
async def query_detail(request_id: str, request: Request) -> dict[str, Any]:
    artifact = request.app.state.query_artifacts.get(request_id)
    run = await request.app.state.runs.get(request_id)
    events = await request.app.state.runs.events(request_id)
    return {
        "query": artifact,
        "run": run.model_dump(mode="json") if run else None,
        "events": [event.model_dump(mode="json") for event in events],
    }


@router.get("/runs")
async def runs(request: Request, tenant_id: str | None = Query(None)) -> dict[str, Any]:
    records = await request.app.state.runs.list(tenant_id=tenant_id)
    return {"runs": [record.model_dump(mode="json") for record in records]}


@router.get("/runs/{request_id}")
async def run_detail(request_id: str, request: Request) -> dict[str, Any]:
    run = await request.app.state.runs.get(request_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    events = await request.app.state.runs.events(request_id)
    return {
        "run": run.model_dump(mode="json"),
        "events": [event.model_dump(mode="json") for event in events],
    }


@router.get("/runs/{request_id}/events")
async def run_events(
    request_id: str,
    request: Request,
    after_sequence: int = Query(0),
) -> StreamingResponse:
    async def event_stream():
        sequence = after_sequence
        while True:
            events = await request.app.state.runs.events(request_id, sequence)
            for event in events:
                sequence = max(sequence, event.sequence)
                yield f"event: {event.event_type}\ndata: {event.model_dump_json()}\n\n"
            run = await request.app.state.runs.get(request_id)
            if run and run.status in {"completed", "failed", "cancelled", "blocked"}:
                yield f"event: run_status\ndata: {run.model_dump_json()}\n\n"
                break
            await asyncio.sleep(0.5)
            yield "event: heartbeat\ndata: {}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/runs/{request_id}/cancel")
async def cancel_run(request_id: str, request: Request) -> dict[str, Any]:
    run = await request.app.state.runs.cancel(request_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return {"run": run.model_dump(mode="json")}


@router.post("/runs/{request_id}/retry")
async def retry_run(request_id: str, request: Request) -> dict[str, Any]:
    submitted = await request.app.state.runtime.retry_run(request_id)
    return submitted.model_dump(mode="json")


@router.get("/runtime")
async def runtime(request: Request) -> dict[str, Any]:
    settings = request.app.state.settings
    return {
        "app_env": settings.app_env,
        "llm_provider": settings.llm_provider,
        "llm_model": settings.ollama_model if settings.llm_provider == "ollama" else settings.openai_model,
        "replay_similarity_threshold": settings.replay_similarity_threshold,
        "cache_ttl_seconds": settings.cache_ttl_seconds,
        "temporal_address": settings.temporal_address,
        "temporal_namespace": settings.temporal_namespace,
        "temporal_task_queue": settings.temporal_task_queue,
        "langfuse_enabled": request.app.state.langfuse.enabled,
        "otel_enabled": bool(settings.otel_exporter_otlp_endpoint),
        "production_mode": settings.production_mode,
        "strict_runtime": settings.strict_runtime,
        "allow_direct_executor_fallback": settings.allow_direct_executor_fallback,
        "auto_approve_local_workflows": settings.auto_approve_local_workflows,
        "max_concurrent_runs_per_tenant": settings.max_concurrent_runs_per_tenant,
        "tool_contracts": {
            name: contract.model_dump(mode="json") for name, contract in TOOL_CONTRACTS.items()
        },
    }


@router.get("/audit")
async def audit(request: Request) -> dict[str, Any]:
    return {"events": request.app.state.recent_audit_events}


@router.get("/memory")
async def memory(request: Request) -> dict[str, Any]:
    fallback = request.app.state.memory.fallback
    return {
        "entities": list(fallback.entities.values()),
        "relationships": fallback.relationships,
        "entity_counts": {key: len(value) for key, value in fallback.by_type.items()},
    }


@router.post("/schedule")
async def schedule(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    schedule_id = payload.get("schedule_id") or f"yield-health-{uuid.uuid4().hex[:8]}"
    every_minutes = int(payload.get("every_minutes", 30))
    query = payload.get("query", "Analyze yield excursion for tool T123 for last 24 hours")
    ask_payload = AskRequest(query=query, user_id=payload.get("user_id", "scheduler"))
    intent = await request.app.state.llm.canonicalize_intent(ask_payload.query)
    plan = await request.app.state.agent.plan(intent)
    template = WorkflowTemplate(
        canonical_intent=intent.canonical_intent,
        workflow_type=plan.workflow_type,
        required_params=plan.required_params,
        steps=plan.steps,
        validation_rules=plan.validation_rules,
    )
    execution = ExecutionRequest(
        request_id=f"scheduled_{uuid.uuid4().hex}",
        query=query,
        user_id=ask_payload.user_id,
        workflow=template,
        bound_params=intent.parameters,
    )
    try:
        created = await create_interval_schedule(request.app.state.settings, schedule_id, every_minutes, execution)
        status = "created"
        note = ""
    except Exception as exc:
        created = schedule_id
        status = "registered_local_fallback"
        note = f"Temporal unavailable: {exc}"
    schedule_record = {
        "schedule_id": schedule_id,
        "every_minutes": every_minutes,
        "query": query,
        "status": status,
        "note": note,
    }
    request.app.state.schedules.insert(0, schedule_record)
    request.app.state.schedules = request.app.state.schedules[:50]
    return {"schedule_id": created, "every_minutes": every_minutes, "query": query, "status": status}


@router.get("/schedules")
async def schedules(request: Request) -> dict[str, Any]:
    return {"schedules": request.app.state.schedules}


def _require_approver(request: Request) -> str:
    role = request.headers.get("x-user-role", "operator")
    actor = request.headers.get("x-user-id", "api-user")
    if role not in {"approver", "admin"}:
        raise HTTPException(status_code=403, detail="Workflow approval requires approver or admin role")
    return actor


@router.post("/workflows/{workflow_id}/approve")
async def approve_workflow(workflow_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
    actor = _require_approver(request)
    template = await request.app.state.registry.update_approval_state(
        workflow_id,
        "active",
        actor=actor,
        notes=payload.get("review_notes"),
        policy_version=payload.get("policy_version", "replay-policy-v1"),
    )
    if not template:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await request.app.state.db.audit(
        payload.get("request_id", f"approval_{workflow_id}"),
        workflow_id,
        "workflow_approved",
        {"actor": actor, "review_notes": payload.get("review_notes")},
    )
    return {"workflow": template.model_dump(mode="json")}


@router.post("/workflows/{workflow_id}/deprecate")
async def deprecate_workflow(workflow_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
    actor = _require_approver(request)
    template = await request.app.state.registry.update_approval_state(
        workflow_id,
        "deprecated",
        actor=actor,
        notes=payload.get("review_notes"),
        policy_version=payload.get("policy_version", "replay-policy-v1"),
    )
    if not template:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await request.app.state.db.audit(
        payload.get("request_id", f"deprecate_{workflow_id}"),
        workflow_id,
        "workflow_deprecated",
        {"actor": actor, "review_notes": payload.get("review_notes")},
    )
    return {"workflow": template.model_dump(mode="json")}
