from __future__ import annotations

from typing import Any

from app.agents.schemas import CanonicalIntent, PromptUnderstanding, ReplayContract, WorkflowTemplate

YIELD_REQUIRED_EVIDENCE = [
    "lot_history",
    "yield_timeseries",
    "tool_telemetry",
    "maintenance_events",
    "excursion_detection",
    "signal_correlation",
    "recommended_actions",
]

YIELD_REQUIRED_TOOLS = [
    "get_lot_data",
    "get_yield_data",
    "get_tool_telemetry",
    "get_maintenance_events",
    "detect_excursion",
    "correlate_signals",
    "recommend_actions",
    "summarize_findings",
]

BLOCKED_OBJECTIVE_TERMS = {
    "compare": "comparison",
    "versus": "comparison",
    " vs ": "comparison",
    "predict": "prediction",
    "forecast": "prediction",
    "tomorrow": "prediction",
    "automatically release": "action_execution",
    "release held": "action_execution",
    "approve": "approval",
    "approval": "approval",
    "maintenance history only": "evidence_restriction",
    "metrology only": "evidence_restriction",
}


class ReplayContractExtractor:
    def from_intent(self, intent: CanonicalIntent, query: str) -> ReplayContract:
        lowered = f" {query.lower()} "
        constraints: dict[str, Any] = {}
        objective = "yield_excursion_analysis"
        output_contract = "yield_excursion_summary_with_evidence_and_actions"
        required_evidence = list(YIELD_REQUIRED_EVIDENCE)

        for term, constraint in BLOCKED_OBJECTIVE_TERMS.items():
            if term in lowered:
                constraints[constraint] = True

        if constraints.get("comparison"):
            objective = "compare_yield_excursions"
            output_contract = "comparative_yield_analysis"
        elif constraints.get("prediction"):
            objective = "predict_yield_excursion"
            output_contract = "prediction"
        elif constraints.get("action_execution"):
            objective = "execute_operational_action"
            output_contract = "action_execution_result"
        elif constraints.get("approval"):
            objective = "approval_decision"
            output_contract = "approval_result"
        elif constraints.get("evidence_restriction"):
            objective = "restricted_evidence_root_cause"
            required_evidence = ["maintenance_events"]

        return ReplayContract(
            workflow_type=intent.workflow_type,
            intent_class="yield_excursion_investigation"
            if intent.workflow_type == "yield_excursion_analysis"
            else "factory_investigation",
            objective=objective,
            required_evidence=required_evidence,
            required_tools=list(YIELD_REQUIRED_TOOLS),
            output_contract=output_contract,
            bindable_params=["tool_id", "time_range"],
            non_bindable_constraints=constraints,
            risk_tier="high" if constraints.get("action_execution") or constraints.get("approval") else "low",
            tool_version_policy={tool: "mock-fab-tools-v1" for tool in YIELD_REQUIRED_TOOLS},
        )

    def from_understanding(
        self, intent: CanonicalIntent, understanding: PromptUnderstanding
    ) -> ReplayContract:
        constraints = {
            ambiguity: True for ambiguity in understanding.ambiguities
        }
        if understanding.objective != "yield_excursion_analysis":
            constraints[understanding.objective] = True
        return ReplayContract(
            workflow_type=intent.workflow_type,
            intent_class=understanding.intent_class,
            objective=understanding.objective,
            required_evidence=list(understanding.evidence_scope),
            required_tools=list(YIELD_REQUIRED_TOOLS),
            output_contract=understanding.output_type,
            bindable_params=["tool_id", "time_range"],
            non_bindable_constraints=constraints,
            risk_tier=understanding.risk_level,
            tool_version_policy={tool: "mock-fab-tools-v1" for tool in YIELD_REQUIRED_TOOLS},
        )

    def from_template(self, template: WorkflowTemplate) -> ReplayContract:
        if template.replay_contract:
            return template.replay_contract
        return ReplayContract(
            workflow_type=template.workflow_type,
            intent_class="yield_excursion_investigation",
            objective="yield_excursion_analysis",
            required_evidence=list(YIELD_REQUIRED_EVIDENCE),
            required_tools=[step.tool for step in template.steps],
            output_contract="yield_excursion_summary_with_evidence_and_actions",
            bindable_params=list(template.required_params),
            non_bindable_constraints={},
            risk_tier="low",
            tool_version_policy=template.tool_versions,
        )
