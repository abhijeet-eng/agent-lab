from __future__ import annotations

import logging
import asyncio
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from app.agents.llm_provider import LLMProvider
from app.agents.schemas import (
    AskRequest,
    AskResponse,
    AskSubmitResponse,
    ExecutionRequest,
    RunRecord,
    WorkflowTemplate,
)
from app.agents.tools import TOOL_VERSION
from app.agents.yield_agent import YieldInvestigationAgent
from app.api.middleware import RequestContextMiddleware
from app.api.routes import router
from app.cache.redis_client import Cache
from app.config import get_settings
from app.db.database import Database
from app.memory.graphiti_client import GraphitiMemoryClient
from app.memory.memory_writer import MemoryWriter
from app.observability.logging import configure_logging
from app.observability.metrics import (
    ASK_COUNTER,
    DEPENDENCY_DEGRADATIONS,
    PLANNER_CALLS,
    QUALITY_GATES,
    REPLAY_DECISIONS,
    REPLAY_BLOCKS,
    RUN_EVENTS,
    RUN_QUEUE_DEPTH,
)
from app.observability.tracing import LangfuseClient, configure_tracing, span
from app.replay.param_binder import ParameterBinder
from app.replay.contracts import ReplayContractExtractor
from app.replay.prompt_understanding import PromptUnderstandingExtractor
from app.replay.quality import AnswerQualityValidator
from app.replay.replay_decider import ReplayDecider
from app.replay.workflow_registry import WorkflowRegistry
from app.runs.store import RunStore
from app.security.auth import APIKeyMiddleware
from app.workflows.executor import WorkflowExecutor

logger = logging.getLogger(__name__)


class DependencyUnavailableError(RuntimeError):
    def __init__(self, failed_gates: list[str]):
        self.failed_gates = failed_gates
        super().__init__("Production runtime dependency gate failed: " + ", ".join(failed_gates))


class BackpressureError(RuntimeError):
    pass


class AgentReplayRuntime:
    def __init__(self, app: FastAPI):
        self.app = app
        self.active_runs_by_tenant: dict[str, int] = defaultdict(int)

    async def submit_ask(self, payload: AskRequest) -> AskSubmitResponse:
        request_id = f"req_{uuid.uuid4().hex}"
        trace_id = f"trace_{uuid.uuid4().hex}"
        await self._assert_runtime_ready()
        await self._assert_capacity(payload.tenant_id)
        await self.app.state.runs.create(
            RunRecord(
                request_id=request_id,
                status="queued",
                query=payload.query,
                user_id=payload.user_id,
                tenant_id=payload.tenant_id,
                trace_id=trace_id,
            )
        )
        await self.app.state.runs.append_event(
            request_id,
            "run_queued",
            {"query": payload.query, "user_id": payload.user_id, "tenant_id": payload.tenant_id, "trace_id": trace_id},
        )
        asyncio.create_task(self._run_background(payload, request_id, trace_id))
        return AskSubmitResponse(
            request_id=request_id,
            status="queued",
            status_url=f"/runs/{request_id}",
            stream_url=f"/runs/{request_id}/events",
        )

    async def retry_run(self, request_id: str) -> AskSubmitResponse:
        new_request_id = f"req_{uuid.uuid4().hex}"
        run = await self.app.state.runs.retry_from(request_id, new_request_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        payload = AskRequest(query=run.query, user_id=run.user_id, tenant_id=run.tenant_id)
        asyncio.create_task(self._run_background(payload, new_request_id, run.trace_id or f"trace_{uuid.uuid4().hex}"))
        return AskSubmitResponse(
            request_id=new_request_id,
            status="queued",
            status_url=f"/runs/{new_request_id}",
            stream_url=f"/runs/{new_request_id}/events",
        )

    async def _run_background(self, payload: AskRequest, request_id: str, trace_id: str | None) -> None:
        try:
            await self.handle_ask(payload, request_id=request_id, trace_id=trace_id)
        except Exception as exc:
            logger.exception("background_run_failed", extra={"request_id": request_id})
            await self.app.state.runs.append_event(request_id, "run_failed", {"error": str(exc)})
            await self.app.state.runs.update(
                request_id,
                status="failed",
                error={"type": exc.__class__.__name__, "message": str(exc)},
                recovery_guidance="Inspect run events and retry after correcting the failed dependency or input.",
            )

    async def handle_ask(
        self,
        payload: AskRequest,
        emit: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
        request_id: str | None = None,
        trace_id: str | None = None,
    ) -> AskResponse:
        request_id = request_id or f"req_{uuid.uuid4().hex}"
        trace_id = trace_id or f"trace_{uuid.uuid4().hex}"
        await self._assert_runtime_ready()
        await self._assert_capacity(payload.tenant_id)
        self._acquire_slot(payload.tenant_id)

        with span("ask"):
            cache_key = f"idempotency:{payload.tenant_id}:{payload.user_id}:{payload.query.lower().strip()}"
            artifact: dict[str, Any] = {
                "request_id": request_id,
                "query": payload.query,
                "user_id": payload.user_id,
                "tenant_id": payload.tenant_id,
                "trace_id": trace_id,
                "cache_key": cache_key,
                "cache_status": "miss",
                "events": [],
            }
            self.app.state.query_artifacts[request_id] = artifact
            if not await self.app.state.runs.get(request_id):
                await self.app.state.runs.create(
                    RunRecord(
                        request_id=request_id,
                        status="running",
                        query=payload.query,
                        user_id=payload.user_id,
                        tenant_id=payload.tenant_id,
                        trace_id=trace_id,
                    )
                )

            async def record(event_type: str, data: dict[str, Any]) -> None:
                event = {"event_type": event_type, "data": data, "created_at": datetime.now(timezone.utc).isoformat()}
                artifact["events"].append(event)
                await self.app.state.runs.append_event(request_id, event_type, data)
                RUN_EVENTS.labels(event_type).inc()
                if event_type == "activity_heartbeat":
                    run = await self.app.state.runs.get(request_id)
                    partial = dict(run.partial_outputs if run else {})
                    partial.update(data.get("partial_outputs", {}))
                    await self.app.state.runs.update(request_id, partial_outputs=partial)
                if emit:
                    await emit(event_type, {"request_id": request_id, **data})

            try:
                cached = await self.app.state.cache.get_json(cache_key)
                if cached:
                    cached = {**cached, "request_id": request_id, "run_status": "completed"}
                    artifact["cache_status"] = "hit"
                    await record("cache_hit", {"cache_key": cache_key})
                    await self.app.state.runs.update(
                        request_id,
                        status="completed",
                        result=cached.get("result"),
                        workflow_id=cached.get("workflow_id"),
                        mode=cached.get("mode"),
                        canonical_intent=cached.get("canonical_intent"),
                        bound_params=cached.get("bound_params", {}),
                        quality_report=cached.get("quality_report"),
                    )
                    return AskResponse(**cached)

                await record(
                    "request_received",
                    {"query": payload.query, "user_id": payload.user_id, "tenant_id": payload.tenant_id},
                )
                await self.app.state.runs.update(request_id, status="running")

                intent = await self.app.state.llm.canonicalize_intent(payload.query)
                artifact["canonical_intent"] = intent.model_dump(mode="json")
                await record("intent_canonicalized", artifact["canonical_intent"])
                await self.app.state.runs.update(
                    request_id,
                    status="canonicalized",
                    canonical_intent=intent.canonical_intent,
                )
                baseline_understanding = await self.app.state.understanding.understand(payload.query, intent)
                understanding = await self.app.state.llm.classify_prompt_understanding(
                    payload.query, intent, baseline_understanding
                )
                artifact["prompt_understanding"] = understanding.model_dump(mode="json")
                await record("prompt_understood", artifact["prompt_understanding"])
                await self.app.state.runs.update(
                    request_id,
                    prompt_understanding=artifact["prompt_understanding"],
                )
                request_contract = self.app.state.contracts.from_understanding(intent, understanding)
                artifact["request_contract"] = request_contract.model_dump(mode="json")
                await record("replay_contract_extracted", artifact["request_contract"])
                await self.app.state.runs.update(
                    request_id,
                    request_contract=artifact["request_contract"],
                )

                if understanding.should_clarify and (
                    understanding.risk_level == "high" or understanding.confidence < 0.65
                ):
                    blocked_result = {
                        "summary": "Run blocked before execution because the request is ambiguous or high risk.",
                        "recommendation": "Clarify the intended operation, evidence scope, and whether any production action is requested.",
                        "blocked_reason": "prompt_understanding_requires_clarification",
                        "failed_gates": ["prompt_understanding_confidence", *understanding.ambiguities],
                    }
                    quality_report = {
                        "grounded": False,
                        "evidence_sufficient": False,
                        "confidence": understanding.confidence,
                        "missing_evidence": list(understanding.evidence_scope),
                        "unsupported_claims": ["execution_blocked_before_tool_evidence"],
                        "evidence_citations": [],
                        "quality_gate_status": "blocked",
                        "notes": ["No workflow was executed because prompt understanding was not safe enough."],
                    }
                    blocked_result["quality_report"] = quality_report
                    response = AskResponse(
                        request_id=request_id,
                        mode="planned",
                        workflow_id="blocked",
                        canonical_intent=intent.canonical_intent,
                        similarity_score=0.0,
                        bound_params={},
                        result=blocked_result,
                        run_status="blocked",
                        quality_report=quality_report,
                    )
                    await record("run_blocked", blocked_result)
                    await self.app.state.runs.update(
                        request_id,
                        status="blocked",
                        result=blocked_result,
                        quality_report=quality_report,
                        blocked_reason="prompt_understanding_requires_clarification",
                        failed_gates=blocked_result["failed_gates"],
                        recovery_guidance=blocked_result["recommendation"],
                    )
                    artifact["response"] = response.model_dump(mode="json")
                    return response

                candidate = await self.app.state.registry.find_similar(intent.canonical_intent)
                verifier_result = None
                if (
                    self.app.state.settings.enable_replay_verifier
                    and candidate
                    and candidate.score >= self.app.state.decider.threshold
                    and (
                        understanding.confidence < 0.9
                        or understanding.risk_level != "low"
                        or understanding.ambiguities
                    )
                ):
                    candidate_contract = self.app.state.contracts.from_template(candidate.template)
                    deterministic_probe = self.app.state.decider.decide(candidate, request_contract)
                    if deterministic_probe.contract_match:
                        try:
                            verifier_result = await self.app.state.llm.verify_replay_compatibility(
                                request_contract, candidate_contract
                            )
                        except Exception as exc:
                            verifier_result = None
                            await record("replay_verifier_unavailable", {"error": str(exc)})
                        else:
                            await record("replay_verifier_result", verifier_result.model_dump(mode="json"))
                decision = self.app.state.decider.decide(candidate, request_contract, verifier_result)
                if understanding.should_clarify and decision.should_replay:
                    decision = self.app.state.decider.block_for_prompt_understanding(decision, understanding)
                artifact["replay_decision"] = {
                    "should_replay": decision.should_replay,
                    "reason": decision.reason,
                    "similarity_score": decision.similarity_score,
                    "candidate_workflow_id": decision.template.workflow_id if decision.template else None,
                    "candidate_score": decision.candidate_score,
                    "contract_match": decision.contract_match,
                    "failed_gates": list(decision.failed_gates),
                    "verifier_result": decision.verifier_result.model_dump(mode="json")
                    if decision.verifier_result
                    else None,
                    "replay_allowed": decision.replay_allowed,
                    "details": decision.details,
                    "prompt_confidence": understanding.confidence,
                    "prompt_ambiguities": understanding.ambiguities,
                }
                await record("replay_decision", artifact["replay_decision"])
                if not decision.should_replay:
                    REPLAY_BLOCKS.labels(decision.reason).inc()
                await self.app.state.runs.update(
                    request_id,
                    status="replay_decided",
                    replay_decision=artifact["replay_decision"],
                )
                REPLAY_DECISIONS.labels("replay" if decision.should_replay else "plan").inc()

                if decision.should_replay and decision.template:
                    mode = "replayed"
                    template = decision.template
                    await record(
                        "workflow_reused",
                        {"workflow_id": template.workflow_id, "workflow_type": template.workflow_type},
                    )
                    await self.app.state.runs.update(
                        request_id,
                        status="replayed",
                        workflow_id=template.workflow_id,
                        workflow_snapshot=template.model_dump(mode="json"),
                        mode=mode,
                    )
                else:
                    mode = "planned"
                    PLANNER_CALLS.inc()
                    await record("planner_started", {"provider": self.app.state.settings.llm_provider})
                    plan = await self.app.state.agent.plan(intent)
                    local_auto_approved = (
                        self.app.state.settings.auto_approve_local_workflows
                        and not self.app.state.settings.production_mode
                    )
                    template = WorkflowTemplate(
                        canonical_intent=intent.canonical_intent,
                        workflow_type=plan.workflow_type,
                        required_params=plan.required_params,
                        steps=plan.steps,
                        tool_versions={
                            "get_lot_data": TOOL_VERSION,
                            "get_yield_data": TOOL_VERSION,
                            "get_tool_telemetry": TOOL_VERSION,
                            "get_maintenance_events": TOOL_VERSION,
                            "detect_excursion": TOOL_VERSION,
                            "correlate_signals": TOOL_VERSION,
                            "recommend_actions": TOOL_VERSION,
                            "summarize_findings": TOOL_VERSION,
                        },
                        validation_rules=plan.validation_rules,
                        replay_contract=request_contract,
                        approval_state="active" if local_auto_approved else "draft",
                        approved_by="system-local-auto-approval" if local_auto_approved else None,
                        approved_at=datetime.now(timezone.utc) if local_auto_approved else None,
                    )
                    await self.app.state.registry.store(template)
                    await record(
                        "workflow_generated",
                        {
                            "workflow_id": template.workflow_id,
                            "workflow": template.model_dump(mode="json"),
                        },
                    )
                    await self.app.state.runs.update(
                        request_id,
                        status="planned",
                        workflow_id=template.workflow_id,
                        workflow_snapshot=template.model_dump(mode="json"),
                        mode=mode,
                    )

                bound_params = self.app.state.binder.bind(template, intent)
                artifact["workflow"] = template.model_dump(mode="json")
                artifact["mode"] = mode
                artifact["bound_params"] = bound_params
                await record("parameters_bound", {"bound_params": bound_params})
                await self.app.state.runs.update(request_id, bound_params=bound_params)
                execution = ExecutionRequest(
                    request_id=request_id,
                    query=payload.query,
                    user_id=payload.user_id,
                    tenant_id=payload.tenant_id,
                    trace_id=trace_id,
                    workflow=template,
                    bound_params=bound_params,
                )
                await self._audit(
                    request_id,
                    template.workflow_id,
                    "workflow_execution_started",
                    {"mode": mode, "similarity_score": decision.similarity_score, "bound_params": bound_params},
                    tenant_id=payload.tenant_id,
                    trace_id=trace_id,
                )
                try:
                    result = await self.app.state.executor.execute(execution, mode, record)
                    quality_report = self.app.state.quality.validate(result, understanding)
                    if quality_report.quality_gate_status == "blocked":
                        result["summary"] = "Result blocked by quality gate; evidence is insufficient for a reliable answer."
                        result["recommendation"] = "Collect missing evidence and retry the investigation."
                    result["quality_report"] = quality_report.model_dump(mode="json")
                    artifact["execution_result"] = result
                    artifact["answer_quality"] = quality_report.model_dump(mode="json")
                    await record("answer_quality_validated", artifact["answer_quality"])
                    QUALITY_GATES.labels(quality_report.quality_gate_status).inc()
                    await self.app.state.registry.mark_success(template.workflow_id)
                    ASK_COUNTER.labels(mode, "ok").inc()
                except Exception:
                    await self.app.state.registry.mark_failure(template.workflow_id)
                    ASK_COUNTER.labels(mode, "error").inc()
                    raise

                await self.app.state.memory_writer.record_execution(
                    request_id, payload, template, bound_params, result
                )
                artifact["memory_snapshot"] = self._memory_snapshot()
                await record("memory_written", artifact["memory_snapshot"])
                await self._audit(
                    request_id,
                    template.workflow_id,
                    "workflow_execution_completed",
                    {"mode": mode, "result_summary": result.get("summary")},
                    tenant_id=payload.tenant_id,
                    trace_id=trace_id,
                )
                response = AskResponse(
                    request_id=request_id,
                    mode=mode,
                    workflow_id=template.workflow_id,
                    canonical_intent=intent.canonical_intent,
                    similarity_score=round(decision.similarity_score, 4),
                    bound_params=bound_params,
                    result=result,
                    run_status="completed",
                    quality_report=result.get("quality_report"),
                )
                artifact["response"] = response.model_dump(mode="json")
                await self.app.state.runs.update(
                    request_id,
                    status="completed",
                    result=result,
                    quality_report=result.get("quality_report"),
                    workflow_id=template.workflow_id,
                    mode=mode,
                )
                artifact["audit_events"] = [
                    event for event in self.app.state.recent_audit_events if event["request_id"] == request_id
                ]
                self.app.state.recent_executions.insert(
                    0,
                    {
                        "request_id": request_id,
                        "workflow_id": template.workflow_id,
                        "mode": mode,
                        "canonical_intent": intent.canonical_intent,
                        "similarity_score": round(decision.similarity_score, 4),
                        "bound_params": bound_params,
                        "summary": result.get("summary"),
                        "recommendation": result.get("recommendation"),
                        "quality_report": result.get("quality_report"),
                    },
                )
                self.app.state.recent_executions = self.app.state.recent_executions[:50]
                await self.app.state.cache.set_json(cache_key, response.model_dump(mode="json"))
                await record("response_cached", {"cache_key": cache_key})
                await record("completed", response.model_dump(mode="json"))
                logger.info(
                    "ask_completed",
                    extra={
                        "request_id": request_id,
                        "workflow_id": template.workflow_id,
                        "mode": mode,
                        "similarity_score": decision.similarity_score,
                    },
                )
                return response
            except Exception as exc:
                await record("run_failed", {"error": str(exc), "type": exc.__class__.__name__})
                await self.app.state.runs.update(
                    request_id,
                    status="failed",
                    error={"type": exc.__class__.__name__, "message": str(exc)},
                    recovery_guidance="Inspect run events and retry after correcting the failed dependency or input.",
                )
                raise
            finally:
                self._release_slot(payload.tenant_id)

    async def _assert_runtime_ready(self) -> None:
        settings = self.app.state.settings
        if not settings.production_mode:
            return
        failed: list[str] = []
        if not self.app.state.db.pool:
            failed.append("postgres")
        if not self.app.state.cache.client:
            failed.append("redis")
        if settings.llm_provider == "openai" and not settings.openai_api_key:
            failed.append("openai_api_key")
        if not await self.app.state.executor.temporal_available():
            failed.append("temporal")
        if failed:
            DEPENDENCY_DEGRADATIONS.labels(",".join(failed)).inc()
            raise DependencyUnavailableError(failed)

    async def _assert_capacity(self, tenant_id: str) -> None:
        limit = self.app.state.settings.max_concurrent_runs_per_tenant
        if self.active_runs_by_tenant[tenant_id] >= limit:
            raise BackpressureError(f"Tenant {tenant_id} has reached concurrent run limit {limit}")

    def _acquire_slot(self, tenant_id: str) -> None:
        self.active_runs_by_tenant[tenant_id] += 1
        RUN_QUEUE_DEPTH.labels(tenant_id).set(self.active_runs_by_tenant[tenant_id])

    def _release_slot(self, tenant_id: str) -> None:
        self.active_runs_by_tenant[tenant_id] = max(0, self.active_runs_by_tenant[tenant_id] - 1)
        RUN_QUEUE_DEPTH.labels(tenant_id).set(self.active_runs_by_tenant[tenant_id])

    async def _audit(
        self,
        request_id: str,
        workflow_id: str | None,
        event_type: str,
        payload: dict,
        tenant_id: str = "demo-tenant",
        trace_id: str | None = None,
    ) -> None:
        enriched = {**payload, "tenant_id": tenant_id, "trace_id": trace_id}
        await self.app.state.db.audit(request_id, workflow_id, event_type, enriched)
        self.app.state.recent_audit_events.insert(
            0,
            {
                "request_id": request_id,
                "workflow_id": workflow_id,
                "event_type": event_type,
                "payload": enriched,
            },
        )
        self.app.state.recent_audit_events = self.app.state.recent_audit_events[:100]

    def _memory_snapshot(self) -> dict[str, Any]:
        fallback = self.app.state.memory.fallback
        return {
            "entity_counts": {key: len(value) for key, value in fallback.by_type.items()},
            "entities": list(fallback.entities.values()),
            "relationships": fallback.relationships,
        }


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(title="agent-replay-lab", version="0.1.0")
    app.state.settings = settings
    app.state.db = Database(settings)
    app.state.cache = Cache(settings)
    app.state.runs = RunStore(app.state.db)
    app.state.llm = LLMProvider(settings)
    app.state.agent = YieldInvestigationAgent(app.state.llm)
    app.state.registry = WorkflowRegistry(app.state.db)
    app.state.decider = ReplayDecider(settings.replay_similarity_threshold)
    app.state.contracts = ReplayContractExtractor()
    app.state.understanding = PromptUnderstandingExtractor()
    app.state.quality = AnswerQualityValidator()
    app.state.binder = ParameterBinder()
    app.state.executor = WorkflowExecutor(settings)
    app.state.memory = GraphitiMemoryClient()
    app.state.memory_writer = MemoryWriter(app.state.memory)
    app.state.langfuse = LangfuseClient(settings)
    app.state.recent_executions = []
    app.state.recent_audit_events = []
    app.state.query_artifacts = {}
    app.state.schedules = []
    app.state.runtime = AgentReplayRuntime(app)

    app.add_middleware(APIKeyMiddleware, settings=settings)
    app.add_middleware(RequestContextMiddleware)
    react_assets = Path("ui-react/dist/assets")
    if react_assets.exists():
        app.mount("/react/assets", StaticFiles(directory=react_assets), name="react-assets")
    app.include_router(router)
    configure_tracing(app, settings)

    @app.on_event("startup")
    async def startup() -> None:
        await app.state.db.connect()
        await app.state.cache.connect()
        await app.state.memory.connect()

    @app.on_event("shutdown")
    async def shutdown() -> None:
        await app.state.cache.close()
        await app.state.db.close()

    return app


app = create_app()
