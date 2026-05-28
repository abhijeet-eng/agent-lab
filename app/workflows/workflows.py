from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from app.replay.param_binder import resolve_params
    from app.agents.schemas import ExecutionRequest
    from app.workflows.activities import (
        detect_excursion_activity,
        correlate_signals_activity,
        get_maintenance_events_activity,
        get_lot_data_activity,
        get_tool_telemetry_activity,
        get_yield_data_activity,
        recommend_actions_activity,
        summarize_findings_activity,
    )


ACTIVITY_BY_TOOL = {
    "get_lot_data": get_lot_data_activity,
    "get_yield_data": get_yield_data_activity,
    "get_tool_telemetry": get_tool_telemetry_activity,
    "get_maintenance_events": get_maintenance_events_activity,
    "detect_excursion": detect_excursion_activity,
    "correlate_signals": correlate_signals_activity,
    "recommend_actions": recommend_actions_activity,
    "summarize_findings": summarize_findings_activity,
}


@workflow.defn
class YieldInvestigationWorkflow:
    @workflow.run
    async def run(self, execution: ExecutionRequest) -> dict[str, Any]:
        step_outputs: dict[str, Any] = {}
        executed_steps: list[dict[str, Any]] = []
        retry_policy = RetryPolicy(maximum_attempts=3)
        for step in execution.workflow.steps:
            params = resolve_params(step.params, execution.bound_params, step_outputs)
            output = await workflow.execute_activity(
                ACTIVITY_BY_TOOL[step.tool],
                params,
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )
            step_outputs[step.name] = output
            executed_steps.append(
                {
                    "name": step.name,
                    "tool": step.tool,
                    "params": params,
                    "output": output,
                }
            )
        return {
            "workflow_id": execution.workflow.workflow_id,
            "request_id": execution.request_id,
            "steps": step_outputs,
            "executed_steps": executed_steps,
            "summary": step_outputs.get("summarize_findings", {}).get("summary", "Workflow completed."),
            "recommendation": step_outputs.get("summarize_findings", {}).get("recommendation"),
        }
