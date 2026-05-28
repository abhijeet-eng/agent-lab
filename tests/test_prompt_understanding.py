import pytest

from app.agents.schemas import CanonicalIntent
from app.replay.prompt_understanding import PromptUnderstandingExtractor


@pytest.mark.asyncio
async def test_normal_yield_prompt_has_high_confidence():
    intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
        parameters={"tool_id": "T123", "time_range": "last 24 hours"},
    )

    understanding = await PromptUnderstandingExtractor().understand(
        "Analyze yield excursion for tool T123 for last 24 hours", intent
    )

    assert understanding.objective == "yield_excursion_analysis"
    assert understanding.confidence >= 0.9
    assert understanding.should_clarify is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "objective"),
    [
        ("Compare T123 and T456 yield excursions for last 24 hours", "compare_yield_excursions"),
        ("Predict whether tool T123 will have yield excursion tomorrow", "predict_yield_excursion"),
        ("Approve release for tool T123 yield excursion lots last 24 hours", "approval_decision"),
        (
            "Analyze yield excursion and automatically release held lots for tool T123 last 24 hours",
            "execute_operational_action",
        ),
        (
            "Find root cause using maintenance history only for tool T123 yield excursion last 24 hours",
            "restricted_evidence_root_cause",
        ),
    ],
)
async def test_prompt_understanding_classifies_unsafe_or_changed_objectives(query, objective):
    intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
    )

    understanding = await PromptUnderstandingExtractor().understand(query, intent)

    assert understanding.objective == objective


@pytest.mark.asyncio
async def test_ambiguous_prompt_requests_clarification():
    intent = CanonicalIntent(canonical_intent="factory investigation", workflow_type="factory_investigation")

    understanding = await PromptUnderstandingExtractor().understand("Something is wrong, can you check?", intent)

    assert understanding.should_clarify is True
    assert understanding.confidence < 0.65
