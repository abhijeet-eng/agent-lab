from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from temporalio.client import Client

from app.agents.schemas import ExecutionRequest
from app.config import Settings
from app.observability.metrics import WORKFLOW_DURATION
from app.replay.param_binder import resolve_params
from app.workflows.activities import _run_tool
from app.workflows.workflows import YieldInvestigationWorkflow


class WorkflowExecutor:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def execute(
        self,
        execution: ExecutionRequest,
        mode: str,
        emit: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
    ) -> dict[str, Any]:
        start = time.perf_counter()
        try:
            try:
                result = await self._execute_temporal(execution)
            except Exception:
                if self.settings.production_mode or not self.settings.allow_direct_executor_fallback:
                    raise
                result = await self._execute_direct(execution, emit)
            return result
        finally:
            WORKFLOW_DURATION.labels(mode).observe(time.perf_counter() - start)

    async def _execute_temporal(self, execution: ExecutionRequest) -> dict[str, Any]:
        client = await Client.connect(self.settings.temporal_address, namespace=self.settings.temporal_namespace)
        return await client.execute_workflow(
            YieldInvestigationWorkflow.run,
            execution,
            id=f"{execution.request_id}-{execution.workflow.workflow_id}",
            task_queue=self.settings.temporal_task_queue,
        )

    async def temporal_available(self) -> bool:
        try:
            await Client.connect(self.settings.temporal_address, namespace=self.settings.temporal_namespace)
            return True
        except Exception:
            return False

    async def _execute_direct(
        self,
        execution: ExecutionRequest,
        emit: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
    ) -> dict[str, Any]:
        step_outputs: dict[str, Any] = {}
        executed_steps: list[dict[str, Any]] = []
        for step in execution.workflow.steps:
            params = resolve_params(step.params, execution.bound_params, step_outputs)
            if emit:
                await emit(
                    "activity_started",
                    {"step": step.name, "tool": step.tool, "params": params},
                )
            started = time.perf_counter()
            output = await _run_tool(step.tool, params)
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            step_outputs[step.name] = output
            executed_steps.append(
                {
                    "name": step.name,
                    "tool": step.tool,
                    "params": params,
                    "output": output,
                    "duration_ms": duration_ms,
                }
            )
            if emit:
                await emit(
                    "activity_heartbeat",
                    {
                        "step": step.name,
                        "tool": step.tool,
                        "partial_outputs": {step.name: output},
                    },
                )
                await emit(
                    "activity_completed",
                    {
                        "step": step.name,
                        "tool": step.tool,
                        "duration_ms": duration_ms,
                        "output": output,
                    },
                )
        return {
            "workflow_id": execution.workflow.workflow_id,
            "request_id": execution.request_id,
            "steps": step_outputs,
            "executed_steps": executed_steps,
            "summary": step_outputs.get("summarize_findings", {}).get("summary", "Workflow completed."),
            "recommendation": step_outputs.get("summarize_findings", {}).get("recommendation"),
        }
