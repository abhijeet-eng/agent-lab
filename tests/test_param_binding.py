import pytest

from app.agents.planner import deterministic_yield_plan
from app.agents.schemas import CanonicalIntent, WorkflowTemplate
from app.replay.param_binder import ParameterBinder, ParameterBindingError, resolve_params


def _template():
    intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
        parameters={"tool_id": "T123", "time_range": "last 24 hours"},
    )
    plan = deterministic_yield_plan(intent)
    return WorkflowTemplate(
        canonical_intent=intent.canonical_intent,
        workflow_type=plan.workflow_type,
        required_params=plan.required_params,
        steps=plan.steps,
    )


def test_parameter_binding_success():
    intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
        parameters={"tool_id": "T456", "time_range": "last 7 days"},
    )
    assert ParameterBinder().bind(_template(), intent) == {
        "tool_id": "T456",
        "time_range": "last 7 days",
    }


def test_parameter_binding_missing_required_param():
    intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
        parameters={"tool_id": "T456"},
    )
    with pytest.raises(ParameterBindingError):
        ParameterBinder().bind(_template(), intent)


def test_resolve_step_output_reference():
    resolved = resolve_params(
        {"yield_data": "$get_yield_data.output", "tool_id": "$tool_id"},
        {"tool_id": "T123"},
        {"get_yield_data": {"points": [1, 2]}},
    )
    assert resolved == {"yield_data": {"points": [1, 2]}, "tool_id": "T123"}
