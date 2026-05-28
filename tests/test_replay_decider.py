from app.agents.planner import deterministic_yield_plan
from app.agents.schemas import CanonicalIntent, ReplayVerifierResult, WorkflowTemplate
from app.agents.schemas import PromptUnderstanding
from app.replay.contracts import ReplayContractExtractor
from app.replay.models import SimilarWorkflow
from app.replay.replay_decider import ReplayDecider


def _template_and_contract(query: str = "Analyze yield excursion for tool T123 for last 24 hours"):
    intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
        parameters={"tool_id": "T123", "time_range": "last 24 hours"},
    )
    plan = deterministic_yield_plan(intent)
    contract = ReplayContractExtractor().from_intent(intent, query)
    template = WorkflowTemplate(
        canonical_intent=intent.canonical_intent,
        workflow_type=plan.workflow_type,
        required_params=plan.required_params,
        steps=plan.steps,
        replay_contract=contract,
        tool_versions=contract.tool_version_policy,
    )
    return template, contract


def test_replay_decider_replays_contract_match_above_threshold():
    template, contract = _template_and_contract()

    decision = ReplayDecider(0.82).decide(SimilarWorkflow(template, 0.93), contract)

    assert decision.should_replay is True
    assert decision.contract_match is True
    assert decision.reason == "contract_match"
    assert decision.template == template


def test_replay_decider_plans_without_candidate():
    decision = ReplayDecider(0.82).decide(None)
    assert decision.should_replay is False
    assert decision.reason == "no_similar_workflow"


def test_high_similarity_objective_mismatch_blocks_replay():
    template, _contract = _template_and_contract()
    request_intent = CanonicalIntent(
        canonical_intent="analyze yield excursion for tool over time range",
        workflow_type="yield_excursion_analysis",
    )
    request_contract = ReplayContractExtractor().from_intent(
        request_intent, "Compare T123 and T456 yield excursions for last 24 hours"
    )

    decision = ReplayDecider(0.82).decide(SimilarWorkflow(template, 1.0), request_contract)

    assert decision.should_replay is False
    assert decision.reason == "contract_mismatch"
    assert "objective" in decision.failed_gates


def test_verifier_rejection_blocks_replay_after_contract_match():
    template, contract = _template_and_contract()
    verifier = ReplayVerifierResult(
        compatible=False,
        reason="requested approval is unsafe",
        risk="high",
        failed_constraints=["verifier"],
    )

    decision = ReplayDecider(0.82).decide(SimilarWorkflow(template, 0.99), contract, verifier)

    assert decision.should_replay is False
    assert decision.reason == "verifier_rejected"


def test_prompt_understanding_clarification_blocks_replay():
    template, contract = _template_and_contract()
    decision = ReplayDecider(0.82).decide(SimilarWorkflow(template, 0.99), contract)
    understanding = PromptUnderstanding(
        intent_class="yield_excursion_investigation",
        objective="yield_excursion_analysis",
        requested_operation="investigate",
        evidence_scope=[],
        output_type="yield_excursion_summary_with_evidence_and_actions",
        confidence=0.5,
        ambiguities=["missing_tool_id"],
        should_clarify=True,
    )

    blocked = ReplayDecider(0.82).block_for_prompt_understanding(decision, understanding)

    assert blocked.should_replay is False
    assert blocked.reason == "prompt_understanding_requires_clarification"


def test_draft_template_does_not_replay_even_with_contract_match():
    template, contract = _template_and_contract()
    template.approval_state = "draft"

    decision = ReplayDecider(0.82).decide(SimilarWorkflow(template, 0.99), contract)

    assert decision.should_replay is False
    assert "workflow_approval_state" in decision.failed_gates


def test_missing_tool_version_blocks_replay():
    template, contract = _template_and_contract()
    template.tool_versions = {}

    decision = ReplayDecider(0.82).decide(SimilarWorkflow(template, 0.99), contract)

    assert decision.should_replay is False
    assert "tool_version_policy" in decision.failed_gates
