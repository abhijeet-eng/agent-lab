from __future__ import annotations

from typing import Any

from app.agents.schemas import AnswerQualityReport, EvidenceCitation, PromptUnderstanding
from app.observability.logging import stable_hash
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
        citations = self._citations(executed_steps)
        summary = str(result.get("summary", "")).lower()
        if "likely_driver" in summary and "correlate_signals" not in executed_tools:
            unsupported.append("likely_driver_without_signal_correlation")
        if result.get("recommendation") and "recommend_actions" not in executed_tools:
            unsupported.append("recommendation_without_recommend_actions")
        if result.get("recommendation") and not self._has_recommendation_evidence(executed_steps):
            unsupported.append("recommendation_without_specific_evidence")
        grounded = not missing and not unsupported
        evidence_sufficient = grounded and bool(executed_steps)
        confidence = 0.9 if grounded else 0.45
        if understanding.confidence < 0.75:
            confidence = min(confidence, understanding.confidence)
        status = "passed" if grounded else "warning"
        if missing and understanding.risk_level in {"medium", "high"}:
            status = "blocked"
        return AnswerQualityReport(
            grounded=grounded,
            evidence_sufficient=evidence_sufficient,
            confidence=round(confidence, 2),
            missing_evidence=missing,
            unsupported_claims=unsupported,
            evidence_citations=citations,
            quality_gate_status=status,
            notes=[] if grounded else ["Result should be treated as provisional."],
        )

    def _citations(self, executed_steps: list[dict[str, Any]]) -> list[EvidenceCitation]:
        evidence_by_tool = {
            "get_lot_data": "lot_history",
            "get_yield_data": "yield_timeseries",
            "get_tool_telemetry": "tool_telemetry",
            "get_maintenance_events": "maintenance_events",
            "detect_excursion": "excursion_detection",
            "correlate_signals": "signal_correlation",
            "recommend_actions": "recommended_actions",
            "summarize_findings": "summary",
        }
        citations: list[EvidenceCitation] = []
        for index, step in enumerate(executed_steps, start=1):
            tool = str(step.get("tool"))
            output = step.get("output", {})
            citations.append(
                EvidenceCitation(
                    citation_id=f"ev-{index:02d}-{tool}",
                    evidence_type=evidence_by_tool.get(tool, "unknown"),
                    tool_name=tool,
                    step_name=str(step.get("name") or tool),
                    output_path=f"executed_steps[{index - 1}].output",
                    output_hash=stable_hash(output),
                    summary=self._summarize_output(tool, output),
                )
            )
        return citations

    @staticmethod
    def _summarize_output(tool: str, output: Any) -> str:
        if not isinstance(output, dict):
            return "Non-dictionary tool output."
        if tool == "get_lot_data":
            return f"{len(output.get('lots', []))} lots for {output.get('tool_id')}"
        if tool == "get_yield_data":
            return f"{len(output.get('points', []))} yield buckets for {output.get('tool_id')}"
        if tool == "get_tool_telemetry":
            return f"{len(output.get('sensors', []))} telemetry buckets for {output.get('tool_id')}"
        if tool == "get_maintenance_events":
            return f"{len(output.get('events', []))} maintenance events for {output.get('tool_id')}"
        if tool == "detect_excursion":
            return f"{output.get('severity')} severity with {len(output.get('excursions', []))} excursions"
        if tool == "correlate_signals":
            return f"driver={output.get('likely_driver')} confidence={output.get('confidence')}"
        if tool == "recommend_actions":
            return f"{len(output.get('actions', []))} recommended actions"
        if tool == "summarize_findings":
            return str(output.get("summary", "summary generated"))
        return "Tool output captured."

    @staticmethod
    def _has_recommendation_evidence(executed_steps: list[dict[str, Any]]) -> bool:
        for step in executed_steps:
            if step.get("tool") == "recommend_actions":
                output = step.get("output", {})
                return bool(isinstance(output, dict) and output.get("actions"))
        return False
