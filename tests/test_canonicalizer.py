import pytest

from app.replay.canonicalizer import IntentCanonicalizer


@pytest.mark.asyncio
async def test_canonicalizes_yield_excursion_query():
    intent = await IntentCanonicalizer().canonicalize("Analyze yield excursion for tool T123 for last 24 hours")

    assert intent.workflow_type == "yield_excursion_analysis"
    assert intent.canonical_intent == "analyze yield excursion for tool over time range"
    assert intent.parameters == {"tool_id": "T123", "time_range": "last 24 hours"}
