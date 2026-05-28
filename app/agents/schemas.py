from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    query: str
    user_id: str = "demo-user"
    tenant_id: str = "demo-tenant"


class CanonicalIntent(BaseModel):
    canonical_intent: str
    workflow_type: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class PromptUnderstanding(BaseModel):
    intent_class: str
    objective: str
    requested_operation: str
    evidence_scope: list[str]
    output_type: str
    actionability: Literal["informational", "recommendation", "approval", "execution"] = "recommendation"
    risk_level: Literal["low", "medium", "high"] = "low"
    confidence: float = 0.0
    ambiguities: list[str] = Field(default_factory=list)
    should_clarify: bool = False


class ReplayContract(BaseModel):
    workflow_type: str
    intent_class: str
    objective: str
    required_evidence: list[str]
    required_tools: list[str]
    output_contract: str
    bindable_params: list[str]
    non_bindable_constraints: dict[str, Any] = Field(default_factory=dict)
    risk_tier: Literal["low", "medium", "high"] = "low"
    tool_version_policy: dict[str, str] = Field(default_factory=dict)


class ReplayVerifierResult(BaseModel):
    compatible: bool
    reason: str
    risk: Literal["low", "medium", "high"] = "low"
    failed_constraints: list[str] = Field(default_factory=list)


class AnswerQualityReport(BaseModel):
    grounded: bool
    evidence_sufficient: bool
    confidence: float
    missing_evidence: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    evidence_citations: list["EvidenceCitation"] = Field(default_factory=list)
    quality_gate_status: Literal["passed", "warning", "blocked"] = "warning"
    notes: list[str] = Field(default_factory=list)


class EvidenceCitation(BaseModel):
    citation_id: str
    evidence_type: str
    tool_name: str
    step_name: str
    output_path: str
    output_hash: str
    summary: str


class ToolContract(BaseModel):
    tool_name: str
    version: str
    evidence_type: str
    side_effect_level: Literal["none", "read", "write", "approval", "execution"] = "read"
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: int = 30
    retry_attempts: int = 3
    idempotency_key_fields: list[str] = Field(default_factory=list)


class WorkflowStep(BaseModel):
    name: str
    tool: str
    params: dict[str, Any] = Field(default_factory=dict)


class WorkflowTemplate(BaseModel):
    workflow_id: str = Field(default_factory=lambda: f"wf_{uuid4().hex}")
    canonical_intent: str
    workflow_type: str
    required_params: list[str]
    steps: list[WorkflowStep]
    tool_versions: dict[str, str] = Field(default_factory=dict)
    validation_rules: dict[str, Any] = Field(default_factory=dict)
    replay_contract: ReplayContract | None = None
    approval_state: Literal["draft", "approved", "active", "deprecated", "blocked"] = "active"
    approved_by: str | None = None
    approved_at: datetime | None = None
    policy_version: str = "replay-policy-v1"
    review_notes: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_used_at: datetime | None = None
    success_count: int = 0
    failure_count: int = 0


class PlanOutput(BaseModel):
    workflow_type: str
    required_params: list[str]
    steps: list[WorkflowStep]
    validation_rules: dict[str, Any] = Field(default_factory=dict)


class ExecutionRequest(BaseModel):
    request_id: str
    query: str
    user_id: str
    tenant_id: str = "demo-tenant"
    trace_id: str | None = None
    workflow: WorkflowTemplate
    bound_params: dict[str, Any]


class AskResponse(BaseModel):
    request_id: str
    mode: Literal["planned", "replayed"]
    workflow_id: str
    canonical_intent: str
    similarity_score: float
    bound_params: dict[str, Any]
    result: dict[str, Any]
    run_status: str = "completed"
    quality_report: dict[str, Any] | None = None


class AskSubmitResponse(BaseModel):
    request_id: str
    status: str
    workflow_id: str | None = None
    status_url: str
    stream_url: str
    blocked_reason: str | None = None
    failed_gates: list[str] = Field(default_factory=list)
    recovery_guidance: str | None = None


class RunEvent(BaseModel):
    request_id: str
    sequence: int = 0
    event_type: str
    data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RunRecord(BaseModel):
    request_id: str
    status: Literal[
        "queued",
        "running",
        "canonicalized",
        "replay_decided",
        "planned",
        "replayed",
        "waiting_for_approval",
        "completed",
        "failed",
        "cancelled",
        "blocked",
    ] = "queued"
    query: str
    user_id: str
    tenant_id: str = "demo-tenant"
    trace_id: str | None = None
    workflow_id: str | None = None
    mode: Literal["planned", "replayed"] | None = None
    canonical_intent: str | None = None
    prompt_understanding: dict[str, Any] | None = None
    replay_decision: dict[str, Any] | None = None
    request_contract: dict[str, Any] | None = None
    workflow_snapshot: dict[str, Any] | None = None
    bound_params: dict[str, Any] = Field(default_factory=dict)
    partial_outputs: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    quality_report: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    blocked_reason: str | None = None
    failed_gates: list[str] = Field(default_factory=list)
    recovery_guidance: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None


AnswerQualityReport.model_rebuild()
