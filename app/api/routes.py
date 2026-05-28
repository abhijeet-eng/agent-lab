from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, StreamingResponse

from app.agents.schemas import AskRequest, AskResponse, ExecutionRequest, WorkflowTemplate
from app.observability.metrics import metrics_response
from app.workflows.schedules import create_interval_schedule

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> dict[str, Any]:
    return {
        "status": "ready",
        "postgres": bool(request.app.state.db.pool),
        "redis": bool(request.app.state.cache.client),
        "temporal_mode": "temporal_with_direct_fallback",
        "llm_provider": request.app.state.settings.llm_provider,
        "llm_model": (
            request.app.state.settings.ollama_model
            if request.app.state.settings.llm_provider == "ollama"
            else request.app.state.settings.openai_model
        ),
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


@router.post("/ask", response_model=AskResponse)
async def ask(payload: AskRequest, request: Request) -> AskResponse:
    return await request.app.state.runtime.handle_ask(payload)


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
    return {"query": request.app.state.query_artifacts.get(request_id)}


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
