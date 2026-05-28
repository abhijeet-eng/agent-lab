from __future__ import annotations

from typing import Any

from app.agents.schemas import AnswerQualityReport, PromptUnderstanding
from app.replay.contracts import YIELD_REQUIRED_EVIDENCE


class AnswerQualityValidator:
    def validate(self, result: dict[str, Any], understanding: PromptUnderstanding) -> AnswerQualityReport:
        executed_steps = result.get("executed_steps", [])
        executed_tools = {step.get("tool") for step in executed_steps}
        required_tools = {
            "lot_history": "get_lot_data",
            "yield_timeseries": "get_yield_data",
            "tool_telemetry": "get_tool_telemetry",
            "maintenance_events": "get_maintenance_events",
            "excursion_detection": "detect_excursion",
            "signal_correlation": "correlate_signals",
            "recommended_actions": "recommend_actions",
        }
        required_evidence = understanding.evidence_scope or YIELD_REQUIRED_EVIDENCE
        missing = [
            evidence
            for evidence in required_evidence
            if evidence in required_tools and required_tools[evidence] not in executed_tools
        ]
        unsupported: list[str] = []
        summary = str(result.get("summary", "")).lower()
        if "likely_driver" in summary and "correlate_signals" not in executed_tools:
            unsupported.append("likely_driver_without_signal_correlation")
        if result.get("recommendation") and "recommend_actions" not in executed_tools:
            unsupported.append("recommendation_without_recommend_actions")
        grounded = not missing and not unsupported
        evidence_sufficient = grounded and bool(executed_steps)
        confidence = 0.9 if grounded else 0.45
        if understanding.confidence < 0.75:
            confidence = min(confidence, understanding.confidence)
        return AnswerQualityReport(
            grounded=grounded,
            evidence_sufficient=evidence_sufficient,
            confidence=round(confidence, 2),
            missing_evidence=missing,
            unsupported_claims=unsupported,
            notes=[] if grounded else ["Result should be treated as provisional."],
        )
