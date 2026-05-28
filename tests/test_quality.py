from app.agents.schemas import PromptUnderstanding
from app.replay.quality import AnswerQualityValidator


def test_answer_quality_passes_when_required_evidence_is_present():
    result = {
        "summary": "T123 last 24 hours: severity=high, excursions=2. likely_driver=endpoint drift.",
        "recommendation": "Hold affected lots.",
        "executed_steps": [
            {"tool": "get_lot_data"},
            {"tool": "get_yield_data"},
            {"tool": "get_tool_telemetry"},
            {"tool": "get_maintenance_events"},
            {"tool": "detect_excursion"},
            {"tool": "correlate_signals"},
            {"tool": "recommend_actions", "output": {"actions": [{"action": "Hold affected lots."}]}},
        ],
    }
    understanding = PromptUnderstanding(
        intent_class="yield_excursion_investigation",
        objective="yield_excursion_analysis",
        requested_operation="investigate",
        evidence_scope=[
            "lot_history",
            "yield_timeseries",
            "tool_telemetry",
            "maintenance_events",
            "excursion_detection",
            "signal_correlation",
            "recommended_actions",
        ],
        output_type="yield_excursion_summary_with_evidence_and_actions",
        confidence=0.92,
    )

    report = AnswerQualityValidator().validate(result, understanding)

    assert report.grounded is True
    assert report.evidence_sufficient is True
    assert report.unsupported_claims == []
    assert report.quality_gate_status == "passed"
    assert report.evidence_citations


def test_answer_quality_flags_unsupported_recommendation():
    result = {
        "summary": "T123 last 24 hours: likely_driver=endpoint drift.",
        "recommendation": "Hold affected lots.",
        "executed_steps": [{"tool": "get_yield_data"}],
    }
    understanding = PromptUnderstanding(
        intent_class="yield_excursion_investigation",
        objective="yield_excursion_analysis",
        requested_operation="investigate",
        evidence_scope=["yield_timeseries", "signal_correlation", "recommended_actions"],
        output_type="yield_excursion_summary_with_evidence_and_actions",
        confidence=0.92,
    )

    report = AnswerQualityValidator().validate(result, understanding)

    assert report.grounded is False
    assert "signal_correlation" in report.missing_evidence
    assert "recommendation_without_recommend_actions" in report.unsupported_claims
    assert report.quality_gate_status == "warning"
