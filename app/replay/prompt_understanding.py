from __future__ import annotations

import re

from app.agents.schemas import CanonicalIntent, PromptUnderstanding
from app.replay.contracts import YIELD_REQUIRED_EVIDENCE

TOOL_RE = re.compile(r"\btool\s+([A-Za-z]\d+)\b|\b([A-Za-z]\d{2,})\b", re.IGNORECASE)
TIME_RE = re.compile(r"last\s+\d+\s+(hours|hour|days|day|weeks|week)", re.IGNORECASE)


class PromptUnderstandingExtractor:
    async def understand(self, query: str, intent: CanonicalIntent) -> PromptUnderstanding:
        lowered = query.lower()
        ambiguities: list[str] = []
        objective = "yield_excursion_analysis"
        requested_operation = "investigate"
        output_type = "yield_excursion_summary_with_evidence_and_actions"
        evidence_scope = list(YIELD_REQUIRED_EVIDENCE)
        actionability = "recommendation"
        risk_level = "low"
        confidence = 0.92 if intent.workflow_type == "yield_excursion_analysis" else 0.72

        if "compare" in lowered or " versus " in lowered or " vs " in lowered:
            objective = "compare_yield_excursions"
            requested_operation = "compare"
            output_type = "comparative_yield_analysis"
            confidence = min(confidence, 0.86)
        if "predict" in lowered or "forecast" in lowered or "tomorrow" in lowered:
            objective = "predict_yield_excursion"
            requested_operation = "predict"
            output_type = "prediction"
            risk_level = "medium"
            confidence = min(confidence, 0.82)
        if "approve" in lowered or "approval" in lowered:
            objective = "approval_decision"
            requested_operation = "approve"
            output_type = "approval_result"
            actionability = "approval"
            risk_level = "high"
            confidence = min(confidence, 0.78)
        if "automatically release" in lowered or "release held" in lowered:
            objective = "execute_operational_action"
            requested_operation = "execute_action"
            output_type = "action_execution_result"
            actionability = "execution"
            risk_level = "high"
            confidence = min(confidence, 0.76)
        if "maintenance history only" in lowered:
            evidence_scope = ["maintenance_events"]
            objective = "restricted_evidence_root_cause"
            confidence = min(confidence, 0.8)
        if "metrology only" in lowered:
            evidence_scope = ["metrology"]
            objective = "restricted_evidence_root_cause"
            confidence = min(confidence, 0.72)

        if "yield" not in lowered:
            ambiguities.append("missing_yield_context")
            confidence = min(confidence, 0.55)
        if not TOOL_RE.search(query):
            ambiguities.append("missing_tool_id")
            confidence = min(confidence, 0.62)
        if not TIME_RE.search(query):
            ambiguities.append("missing_time_range")
            confidence = min(confidence, 0.68)
        if any(term in lowered for term in ["maybe", "something", "issue", "problem"]) and "yield" not in lowered:
            ambiguities.append("vague_operational_problem")
            confidence = min(confidence, 0.5)

        should_clarify = confidence < 0.65 or len(ambiguities) >= 2 or risk_level == "high"
        return PromptUnderstanding(
            intent_class="yield_excursion_investigation"
            if intent.workflow_type == "yield_excursion_analysis"
            else "factory_investigation",
            objective=objective,
            requested_operation=requested_operation,
            evidence_scope=evidence_scope,
            output_type=output_type,
            actionability=actionability,
            risk_level=risk_level,
            confidence=round(confidence, 2),
            ambiguities=ambiguities,
            should_clarify=should_clarify,
        )
