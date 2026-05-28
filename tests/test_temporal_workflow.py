import pytest

from app.agents.planner import deterministic_yield_plan
from app.agents.schemas import CanonicalIntent, ExecutionRequest, WorkflowTemplate
from app.config import Settings
from app.workflows.executor import WorkflowExecutor


@pytest.mark.asyncio
async def test_direct_workflow_execution_replays_deterministic_steps():
    intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
        parameters={"tool_id": "T123", "time_range": "last 24 hours"},
    )
    plan = deterministic_yield_plan(intent)
    template = WorkflowTemplate(
        canonical_intent=intent.canonical_intent,
        workflow_type=plan.workflow_type,
        required_params=plan.required_params,
        steps=plan.steps,
    )
    execution = ExecutionRequest(
        request_id="req_test",
        query="Analyze yield excursion for tool T123 for last 24 hours",
        user_id="demo-user",
        workflow=template,
        bound_params=intent.parameters,
    )

    result = await WorkflowExecutor(Settings(temporal_address="localhost:1"))._execute_direct(execution)

    assert result["workflow_id"] == template.workflow_id
    assert "summarize_findings" in result["steps"]
    assert "T123" in result["summary"]
