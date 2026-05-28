from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.agents.llm_provider import LLMProvider
from app.agents.schemas import AskRequest, AskResponse, ExecutionRequest, WorkflowTemplate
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
from app.observability.metrics import ASK_COUNTER, PLANNER_CALLS, REPLAY_DECISIONS
from app.observability.tracing import LangfuseClient, configure_tracing, span
from app.replay.param_binder import ParameterBinder
from app.replay.contracts import ReplayContractExtractor
from app.replay.prompt_understanding import PromptUnderstandingExtractor
from app.replay.quality import AnswerQualityValidator
from app.replay.replay_decider import ReplayDecider
from app.replay.workflow_registry import WorkflowRegistry
from app.security.auth import APIKeyMiddleware
from app.workflows.executor import WorkflowExecutor

logger = logging.getLogger(__name__)


class AgentReplayRuntime:
    def __init__(self, app: FastAPI):
        self.app = app

    async def handle_ask(
        self,
        payload: AskRequest,
        emit: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
    ) -> AskResponse:
        request_id = f"req_{uuid.uuid4().hex}"
        cache_key = f"idempotency:{payload.user_id}:{payload.query.lower().strip()}"
        cached = await self.app.state.cache.get_json(cache_key)
        if cached:
            if emit:
                await emit("cache_hit", {"request_id": cached["request_id"], "cache_key": cache_key})
            return AskResponse(**cached)

        with span("ask"):
            artifact: dict[str, Any] = {
                "request_id": request_id,
                "query": payload.query,
                "user_id": payload.user_id,
                "cache_key": cache_key,
                "cache_status": "miss",
                "events": [],
            }
            self.app.state.query_artifacts[request_id] = artifact

            async def record(event_type: str, data: dict[str, Any]) -> None:
                event = {"event_type": event_type, "data": data}
                artifact["events"].append(event)
                if emit:
                    await emit(event_type, {"request_id": request_id, **data})

            await record("request_received", {"query": payload.query, "user_id": payload.user_id})
            intent = await self.app.state.llm.canonicalize_intent(payload.query)
            artifact["canonical_intent"] = intent.model_dump(mode="json")
            await record("intent_canonicalized", artifact["canonical_intent"])
            understanding = await self.app.state.understanding.understand(payload.query, intent)
            artifact["prompt_understanding"] = understanding.model_dump(mode="json")
            await record("prompt_understood", artifact["prompt_understanding"])
            request_contract = self.app.state.contracts.from_understanding(intent, understanding)
            artifact["request_contract"] = request_contract.model_dump(mode="json")
            await record("replay_contract_extracted", artifact["request_contract"])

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
            REPLAY_DECISIONS.labels("replay" if decision.should_replay else "plan").inc()

            if decision.should_replay and decision.template:
                mode = "replayed"
                template = decision.template
                await record(
                    "workflow_reused",
                    {"workflow_id": template.workflow_id, "workflow_type": template.workflow_type},
                )
            else:
                mode = "planned"
                PLANNER_CALLS.inc()
                await record("planner_started", {"provider": self.app.state.settings.llm_provider})
                plan = await self.app.state.agent.plan(intent)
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
                )
                await self.app.state.registry.store(template)
                await record(
                    "workflow_generated",
                    {
                        "workflow_id": template.workflow_id,
                        "workflow": template.model_dump(mode="json"),
                    },
                )

            bound_params = self.app.state.binder.bind(template, intent)
            artifact["workflow"] = template.model_dump(mode="json")
            artifact["mode"] = mode
            artifact["bound_params"] = bound_params
            await record("parameters_bound", {"bound_params": bound_params})
            execution = ExecutionRequest(
                request_id=request_id,
                query=payload.query,
                user_id=payload.user_id,
                workflow=template,
                bound_params=bound_params,
            )
            await self._audit(
                request_id,
                template.workflow_id,
                "workflow_execution_started",
                {"mode": mode, "similarity_score": decision.similarity_score, "bound_params": bound_params},
            )
            try:
                result = await self.app.state.executor.execute(execution, mode, record)
                quality_report = self.app.state.quality.validate(result, understanding)
                result["quality_report"] = quality_report.model_dump(mode="json")
                artifact["execution_result"] = result
                artifact["answer_quality"] = quality_report.model_dump(mode="json")
                await record("answer_quality_validated", artifact["answer_quality"])
                await self.app.state.registry.mark_success(template.workflow_id)
                ASK_COUNTER.labels(mode, "ok").inc()
            except Exception as exc:
                await self.app.state.registry.mark_failure(template.workflow_id)
                ASK_COUNTER.labels(mode, "error").inc()
                raise exc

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
            )
            response = AskResponse(
                request_id=request_id,
                mode=mode,
                workflow_id=template.workflow_id,
                canonical_intent=intent.canonical_intent,
                similarity_score=round(decision.similarity_score, 4),
                bound_params=bound_params,
                result=result,
            )
            artifact["response"] = response.model_dump(mode="json")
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

    async def _audit(
        self, request_id: str, workflow_id: str | None, event_type: str, payload: dict
    ) -> None:
        await self.app.state.db.audit(request_id, workflow_id, event_type, payload)
        self.app.state.recent_audit_events.insert(
            0,
            {
                "request_id": request_id,
                "workflow_id": workflow_id,
                "event_type": event_type,
                "payload": payload,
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
