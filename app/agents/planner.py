from __future__ import annotations

from app.agents.schemas import CanonicalIntent, PlanOutput, WorkflowStep


def deterministic_yield_plan(intent: CanonicalIntent) -> PlanOutput:
    return PlanOutput(
        workflow_type=intent.workflow_type,
        required_params=["tool_id", "time_range"],
        steps=[
            WorkflowStep(
                name="get_lot_data",
                tool="get_lot_data",
                params={"tool_id": "$tool_id", "time_range": "$time_range"},
            ),
            WorkflowStep(
                name="get_yield_data",
                tool="get_yield_data",
                params={"tool_id": "$tool_id", "time_range": "$time_range"},
            ),
            WorkflowStep(
                name="get_tool_telemetry",
                tool="get_tool_telemetry",
                params={"tool_id": "$tool_id", "time_range": "$time_range"},
            ),
            WorkflowStep(
                name="get_maintenance_events",
                tool="get_maintenance_events",
                params={"tool_id": "$tool_id", "time_range": "$time_range"},
            ),
            WorkflowStep(
                name="detect_excursion",
                tool="detect_excursion",
                params={"yield_data": "$get_yield_data.output"},
            ),
            WorkflowStep(
                name="correlate_signals",
                tool="correlate_signals",
                params={
                    "excursion": "$detect_excursion.output",
                    "telemetry": "$get_tool_telemetry.output",
                    "lots": "$get_lot_data.output",
                    "maintenance": "$get_maintenance_events.output",
                },
            ),
            WorkflowStep(
                name="recommend_actions",
                tool="recommend_actions",
                params={"correlation": "$correlate_signals.output"},
            ),
            WorkflowStep(
                name="summarize_findings",
                tool="summarize_findings",
                params={"data": "$correlate_signals.output"},
            ),
        ],
        validation_rules={"no_llm_in_workflow": True, "required_tool_versions": "mock-fab-tools-v1"},
    )
