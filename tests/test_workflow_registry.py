import pytest

from app.agents.planner import deterministic_yield_plan
from app.agents.schemas import CanonicalIntent, WorkflowTemplate
from app.replay.workflow_registry import WorkflowRegistry


@pytest.mark.asyncio
async def test_workflow_registry_stores_and_finds_similar_template():
    intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
    )
    plan = deterministic_yield_plan(intent)
    template = WorkflowTemplate(
        canonical_intent=intent.canonical_intent,
        workflow_type=plan.workflow_type,
        required_params=plan.required_params,
        steps=plan.steps,
    )
    registry = WorkflowRegistry()

    await registry.store(template)
    found = await registry.find_similar("analyze yield excursion for tool over time range")

    assert found is not None
    assert found.template.workflow_id == template.workflow_id
    assert found.score >= 0.99


@pytest.mark.asyncio
async def test_workflow_registry_only_replays_active_templates():
    intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
    )
    plan = deterministic_yield_plan(intent)
    template = WorkflowTemplate(
        canonical_intent=intent.canonical_intent,
        workflow_type=plan.workflow_type,
        required_params=plan.required_params,
        steps=plan.steps,
        approval_state="draft",
    )
    registry = WorkflowRegistry()

    await registry.store(template)
    found_before = await registry.find_similar("analyze yield excursion for tool over time range")
    updated = await registry.update_approval_state(template.workflow_id, "active", actor="approver")
    found_after = await registry.find_similar("analyze yield excursion for tool over time range")

    assert found_before is None
    assert updated is not None
    assert updated.approval_state == "active"
    assert found_after is not None
