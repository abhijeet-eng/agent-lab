from __future__ import annotations

from app.agents.schemas import ReplayContract, ReplayVerifierResult, WorkflowTemplate
from app.agents.schemas import PromptUnderstanding
from app.replay.contracts import ReplayContractExtractor
from app.replay.models import ReplayDecision, SimilarWorkflow


class ReplayDecider:
    def __init__(self, threshold: float = 0.82):
        self.threshold = threshold
        self.contracts = ReplayContractExtractor()

    def decide(
        self,
        candidate: SimilarWorkflow | None,
        request_contract: ReplayContract | None = None,
        verifier_result: ReplayVerifierResult | None = None,
    ) -> ReplayDecision:
        if candidate is None:
            return ReplayDecision(False, "no_similar_workflow", 0.0, candidate_score=0.0)
        if candidate.score < self.threshold:
            return ReplayDecision(
                False,
                "similarity_below_threshold",
                candidate.score,
                candidate.template,
                candidate_score=candidate.score,
                failed_gates=("similarity_threshold",),
            )
        if request_contract is None:
            return ReplayDecision(
                False,
                "missing_request_contract",
                candidate.score,
                candidate.template,
                candidate_score=candidate.score,
                failed_gates=("request_contract",),
            )

        failed_gates = self._failed_contract_gates(request_contract, candidate.template)
        if failed_gates:
            return ReplayDecision(
                False,
                "contract_mismatch",
                candidate.score,
                candidate.template,
                candidate_score=candidate.score,
                contract_match=False,
                failed_gates=tuple(failed_gates),
                verifier_result=verifier_result,
                details={
                    "request_contract": request_contract.model_dump(mode="json"),
                    "template_contract": self.contracts.from_template(candidate.template).model_dump(mode="json"),
                },
            )

        if verifier_result and (
            not verifier_result.compatible
            or verifier_result.risk in {"medium", "high"}
            or verifier_result.failed_constraints
        ):
            return ReplayDecision(
                False,
                "verifier_rejected",
                candidate.score,
                candidate.template,
                candidate_score=candidate.score,
                contract_match=True,
                failed_gates=tuple(verifier_result.failed_constraints or ["verifier"]),
                verifier_result=verifier_result,
            )

        return ReplayDecision(
            True,
            "contract_match",
            candidate.score,
            candidate.template,
            candidate_score=candidate.score,
            contract_match=True,
            verifier_result=verifier_result,
            details={
                "request_contract": request_contract.model_dump(mode="json"),
                "template_contract": self.contracts.from_template(candidate.template).model_dump(mode="json"),
            },
        )

    def _failed_contract_gates(
        self, request_contract: ReplayContract, template: WorkflowTemplate
    ) -> list[str]:
        template_contract = self.contracts.from_template(template)
        failed: list[str] = []
        if template.approval_state != "active":
            failed.append("workflow_approval_state")
        if request_contract.workflow_type != template_contract.workflow_type:
            failed.append("workflow_type")
        if request_contract.intent_class != template_contract.intent_class:
            failed.append("intent_class")
        if request_contract.objective != template_contract.objective:
            failed.append("objective")
        if not set(request_contract.required_evidence).issubset(template_contract.required_evidence):
            failed.append("required_evidence")
        if request_contract.required_tools != template_contract.required_tools:
            failed.append("required_tools")
        if request_contract.output_contract != template_contract.output_contract:
            failed.append("output_contract")
        if set(template.required_params) - set(request_contract.bindable_params):
            failed.append("bindable_params")
        if request_contract.non_bindable_constraints != template_contract.non_bindable_constraints:
            failed.append("non_bindable_constraints")
        if request_contract.risk_tier != "low" or template_contract.risk_tier != "low":
            failed.append("risk_tier")
        for tool, required_version in template_contract.tool_version_policy.items():
            actual_version = template.tool_versions.get(tool)
            if actual_version != required_version:
                failed.append("tool_version_policy")
                break
        return failed

    def block_for_prompt_understanding(
        self, decision: ReplayDecision, understanding: PromptUnderstanding
    ) -> ReplayDecision:
        return ReplayDecision(
            False,
            "prompt_understanding_requires_clarification",
            decision.similarity_score,
            decision.template,
            candidate_score=decision.candidate_score,
            contract_match=decision.contract_match,
            failed_gates=tuple(
                list(decision.failed_gates)
                + ["prompt_understanding_confidence" if understanding.confidence < 0.65 else "prompt_ambiguity"]
            ),
            verifier_result=decision.verifier_result,
            details={
                **(decision.details or {}),
                "prompt_understanding": understanding.model_dump(mode="json"),
            },
        )
